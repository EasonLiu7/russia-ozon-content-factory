import base64
import hashlib
import os
from collections.abc import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError

from app.core.config import Settings
from app.modules.storage.s3 import S3StorageAdapter, create_s3_client


@pytest.mark.skipif(
    os.environ.get("RUN_MINIO_CAPABILITY_TEST") != "true",
    reason="requires the fixed Compose MinIO test environment",
)
def test_fixed_minio_enforces_checksum_and_non_overwrite_and_keeps_bucket_private() -> None:
    settings = Settings()
    client = create_s3_client(
        endpoint_url=str(settings.s3_endpoint_url),
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )
    bucket = f"minio-capability-{uuid4().hex}"
    object_key = "probe/synthetic.bin"
    invalid_checksum_key = "probe/invalid-checksum.bin"
    payload = b"fixed-minio-capability-probe"
    checksum = base64.b64encode(hashlib.sha256(payload).digest()).decode("ascii")
    storage = S3StorageAdapter(
        storage_client=client,
        presign_client=client,
        bucket=bucket,
    )

    def run_probe() -> None:
        client.create_bucket(Bucket=bucket)
        upload = storage.create_presigned_put(
            object_key=object_key,
            content_type="application/octet-stream",
            byte_size=len(payload),
            checksum_sha256_base64=checksum,
            expires_seconds=60,
            if_none_match="*",
        )
        _run_http(
            "initial upload", lambda: _put(upload.url, payload, dict(upload.required_headers))
        )

        metadata = storage.head(object_key=object_key)
        assert metadata.byte_size == len(payload)
        assert metadata.content_type == "application/octet-stream"
        assert metadata.checksum_sha256_base64 == checksum

        with pytest.raises(HTTPError) as conflict:
            _put(upload.url, payload, dict(upload.required_headers))
        assert conflict.value.code == 412

        invalid_checksum_upload = storage.create_presigned_put(
            object_key=invalid_checksum_key,
            content_type="application/octet-stream",
            byte_size=len(payload),
            checksum_sha256_base64=checksum,
            expires_seconds=60,
            if_none_match="*",
        )
        altered_payload = b"X" + payload[1:]
        with pytest.raises(HTTPError) as invalid_checksum:
            _put(invalid_checksum_upload.url, altered_payload, dict(invalid_checksum_upload.required_headers))
        assert invalid_checksum.value.code == 400

        with pytest.raises(HTTPError) as anonymous_read:
            urlopen(f"{str(settings.s3_endpoint_url).rstrip('/')}/{bucket}/{object_key}", timeout=5)
        assert anonymous_read.value.code in {401, 403}

    _run_with_cleanup(
        run_probe,
        [
            lambda: client.delete_object(Bucket=bucket, Key=object_key),
            lambda: client.delete_object(Bucket=bucket, Key=invalid_checksum_key),
            lambda: client.delete_bucket(Bucket=bucket),
        ],
    )


def _put(url: str, payload: bytes, headers: dict[str, str]) -> None:
    request = Request(url, data=payload, headers=headers, method="PUT")
    with urlopen(request, timeout=10) as response:
        assert response.status in {200, 201}


def _run_http(step: str, operation: Callable[[], None]) -> None:
    try:
        operation()
    except HTTPError as error:
        sanitized = _unexpected_http_error(step, error)
    else:
        return
    raise sanitized


def _unexpected_http_error(step: str, error: HTTPError) -> RuntimeError:
    return RuntimeError(f"{step} failed with HTTP {error.code}")


def _run_with_cleanup(
    primary: Callable[[], None], cleanup_steps: list[Callable[[], object]]
) -> None:
    primary_error: BaseException | None = None
    try:
        primary()
    except BaseException as error:
        primary_error = error
        raise
    finally:
        cleanup_failed = False
        for cleanup_step in cleanup_steps:
            try:
                cleanup_step()
            except Exception:
                cleanup_failed = True
        if primary_error is None and cleanup_failed:
            raise RuntimeError("capability probe cleanup failed")


def test_unexpected_http_error_is_sanitized_without_url_or_credentials() -> None:
    error = HTTPError(
        "http://minio:9000/private/object?X-Amz-Signature=not-for-output&X-Amz-Credential=nope",
        500,
        "server error",
        hdrs=None,
        fp=None,
    )

    def raise_error() -> None:
        raise error

    with pytest.raises(RuntimeError) as raised:
        _run_http("initial upload", raise_error)

    sanitized = raised.value

    assert str(sanitized) == "initial upload failed with HTTP 500"
    assert "minio" not in str(sanitized).lower()
    assert "?" not in str(sanitized)
    assert "signature" not in str(sanitized).lower()
    assert "credential" not in str(sanitized).lower()
    assert sanitized.__cause__ is None
    assert sanitized.__context__ is None


def test_cleanup_attempts_every_step_without_overwriting_primary_failure() -> None:
    attempted: list[str] = []

    def primary() -> None:
        raise RuntimeError("primary capability failure")

    def cleanup_one() -> None:
        attempted.append("object-one")
        raise _client_error("500")

    def cleanup_two() -> None:
        attempted.append("object-two")
        raise _client_error("500")

    def cleanup_bucket() -> None:
        attempted.append("bucket")
        raise _client_error("500")

    with pytest.raises(RuntimeError, match="primary capability failure"):
        _run_with_cleanup(primary, [cleanup_one, cleanup_two, cleanup_bucket])

    assert attempted == ["object-one", "object-two", "bucket"]


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code}}, "delete_object")
