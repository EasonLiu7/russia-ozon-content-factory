from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError

from app.core.config import Settings
from app.core import container as container_module
from app.modules.storage.s3 import (
    ObjectAlreadyExists,
    ObjectNotFound,
    S3StorageAdapter,
    StorageIntegrityUnavailable,
    StorageUnavailable,
    S3_CONNECT_TIMEOUT_SECONDS,
    S3_OPERATION_MAX_BUDGET_SECONDS,
    S3_READ_TIMEOUT_SECONDS,
    S3_TOTAL_MAX_ATTEMPTS,
)


class RecordingS3Client:
    def __init__(self, *, head_response: dict[str, Any] | None = None) -> None:
        self.head_response = head_response or {}
        self.presign_call: dict[str, Any] | None = None
        self.head_call: dict[str, Any] | None = None
        self.deleted: list[dict[str, str]] = []
        self.put_calls: list[dict[str, object]] = []
        self.close_count = 0

    def generate_presigned_url(self, operation: str, **kwargs: Any) -> str:
        self.presign_call = {"operation": operation, **kwargs}
        return "http://minio:9000/ozon-content-factory/object?redacted"

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        self.head_call = kwargs
        return self.head_response

    def delete_object(self, **kwargs: str) -> None:
        self.deleted.append(kwargs)

    def put_object(self, **kwargs: object) -> dict[str, object]:
        self.put_calls.append(kwargs)
        return {"ChecksumSHA256": kwargs["ChecksumSHA256"]}

    def close(self) -> None:
        self.close_count += 1


def _adapter(
    internal_client: RecordingS3Client,
    public_client: RecordingS3Client | None = None,
) -> S3StorageAdapter:
    return S3StorageAdapter(
        storage_client=internal_client,
        presign_client=public_client or internal_client,
        bucket="ozon-content-factory",
    )


def test_presigned_put_omits_browser_managed_length_and_uses_only_public_client() -> None:
    internal_client = RecordingS3Client()
    public_client = RecordingS3Client()

    upload = _adapter(internal_client, public_client).create_presigned_put(
        object_key="original/1688/123/object.jpg",
        content_type="image/jpeg",
        byte_size=123,
        checksum_sha256_base64="A" * 43 + "=",
        expires_seconds=900,
        if_none_match="*",
    )

    assert public_client.presign_call == {
        "operation": "put_object",
        "Params": {
            "Bucket": "ozon-content-factory",
            "Key": "original/1688/123/object.jpg",
            "ContentType": "image/jpeg",
            "ChecksumSHA256": "A" * 43 + "=",
            "IfNoneMatch": "*",
        },
        "ExpiresIn": 900,
        "HttpMethod": "PUT",
    }
    assert internal_client.presign_call is None
    assert public_client.head_call is None
    assert public_client.deleted == []
    assert upload.required_headers == {
        "Content-Type": "image/jpeg",
        "x-amz-checksum-sha256": "A" * 43 + "=",
        "If-None-Match": "*",
    }
    assert upload.expires_at > datetime.now(timezone.utc)


def test_locked_boto3_defaults_to_sigv2_for_custom_endpoint_without_adapter_policy() -> None:
    client = boto3.client(
        "s3",
        endpoint_url="http://minio:9000",
        region_name="us-east-1",
        aws_access_key_id="example-access-key",
        aws_secret_access_key="example-secret-key",
    )

    parameter_names = _presigned_parameter_names(_presign_with_required_headers(client))

    assert "AWSAccessKeyId" in parameter_names
    assert "X-Amz-Algorithm" not in parameter_names


@pytest.mark.filterwarnings("ignore:datetime.datetime.utcnow.*:DeprecationWarning:botocore.auth")
def test_s3_client_factory_forces_sigv4_and_signs_browser_settable_headers() -> None:
    s3_module = __import__("app.modules.storage.s3", fromlist=["create_s3_client"])
    client = s3_module.create_s3_client(
        endpoint_url="http://minio:9000",
        region="us-east-1",
        access_key_id="example-access-key",
        secret_access_key="example-secret-key",
    )

    url = _presign_with_required_headers(client)
    query = parse_qs(urlparse(url).query, keep_blank_values=True)
    parameter_names = set(query)
    signed_headers = set(query["X-Amz-SignedHeaders"][0].split(";"))

    assert "AWSAccessKeyId" not in parameter_names
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert {
        "content-type",
        "host",
        "if-none-match",
        "x-amz-checksum-sha256",
    } <= signed_headers
    assert "content-length" not in signed_headers


def test_s3_client_factory_bounds_real_network_timeouts_and_sdk_attempts() -> None:
    s3_module = __import__("app.modules.storage.s3", fromlist=["create_s3_client"])
    client = s3_module.create_s3_client(
        endpoint_url="http://minio:9000",
        region="us-east-1",
        access_key_id="example-access-key",
        secret_access_key="example-secret-key",
    )

    config = client.meta.config
    assert config.connect_timeout == S3_CONNECT_TIMEOUT_SECONDS == 5
    assert config.read_timeout == S3_READ_TIMEOUT_SECONDS == 20
    assert config.retries["total_max_attempts"] == S3_TOTAL_MAX_ATTEMPTS == 2
    assert config.retries["mode"] == "standard"
    assert S3_OPERATION_MAX_BUDGET_SECONDS == 60


def test_presigned_put_rejects_any_overwrite_condition_other_than_wildcard() -> None:
    with pytest.raises(ValueError, match="If-None-Match"):
        _adapter(RecordingS3Client()).create_presigned_put(
            object_key="original/1688/123/object.jpg",
            content_type="image/jpeg",
            byte_size=123,
            checksum_sha256_base64="A" * 43 + "=",
            expires_seconds=900,
            if_none_match="",
        )


def test_head_returns_only_server_reported_integrity_metadata() -> None:
    metadata = _adapter(
        RecordingS3Client(
            head_response={
                "ContentLength": 123,
                "ContentType": "image/jpeg",
                "ChecksumSHA256": "A" * 43 + "=",
            }
        )
    ).head(object_key="original/1688/123/object.jpg")

    assert metadata.byte_size == 123
    assert metadata.content_type == "image/jpeg"
    assert metadata.checksum_sha256_base64 == "A" * 43 + "="


def test_put_immutable_uses_internal_client_checksum_and_non_overwrite() -> None:
    internal_client = RecordingS3Client()
    public_client = RecordingS3Client()

    _adapter(internal_client, public_client).put_immutable(
        object_key="organizations/1/generated/images/job/result.png",
        body=b"\x89PNG\r\n\x1a\nsynthetic",
        content_type="image/png",
        checksum_sha256_base64="A" * 43 + "=",
        if_none_match="*",
    )

    assert internal_client.put_calls == [
        {
            "Bucket": "ozon-content-factory",
            "Key": "organizations/1/generated/images/job/result.png",
            "Body": b"\x89PNG\r\n\x1a\nsynthetic",
            "ContentType": "image/png",
            "ChecksumSHA256": "A" * 43 + "=",
            "IfNoneMatch": "*",
        }
    ]
    assert public_client.put_calls == []


def test_put_immutable_requires_non_overwrite_and_matching_server_checksum() -> None:
    client = RecordingS3Client()
    with pytest.raises(ValueError, match="If-None-Match"):
        _adapter(client).put_immutable(
            object_key="generated/result.png",
            body=b"synthetic",
            content_type="image/png",
            checksum_sha256_base64="A" * 43 + "=",
            if_none_match="",
        )

    def wrong_checksum(**_kwargs: object) -> dict[str, object]:
        return {"ChecksumSHA256": "B" * 43 + "="}

    client.put_object = wrong_checksum  # type: ignore[method-assign]
    with pytest.raises(StorageIntegrityUnavailable):
        _adapter(client).put_immutable(
            object_key="generated/result.png",
            body=b"synthetic",
            content_type="image/png",
            checksum_sha256_base64="A" * 43 + "=",
            if_none_match="*",
        )


def test_head_enables_server_checksum_mode() -> None:
    internal_client = RecordingS3Client(
        head_response={
            "ContentLength": 123,
            "ContentType": "image/jpeg",
            "ChecksumSHA256": "A" * 43 + "=",
        }
    )
    public_client = RecordingS3Client()

    _adapter(internal_client, public_client).head(
        object_key="original/1688/123/object.jpg"
    )

    assert internal_client.head_call == {
        "Bucket": "ozon-content-factory",
        "Key": "original/1688/123/object.jpg",
        "ChecksumMode": "ENABLED",
    }
    assert public_client.head_call is None
    assert public_client.presign_call is None


@pytest.mark.parametrize("field", ["ContentLength", "ContentType", "ChecksumSHA256"])
def test_head_fails_closed_when_server_omits_required_integrity_metadata(field: str) -> None:
    response: dict[str, Any] = {
        "ContentLength": 123,
        "ContentType": "image/jpeg",
        "ChecksumSHA256": "A" * 43 + "=",
    }
    response.pop(field)

    with pytest.raises(StorageIntegrityUnavailable):
        _adapter(RecordingS3Client(head_response=response)).head(
            object_key="original/1688/123/object.jpg"
        )


def test_head_maps_not_found_to_domain_error() -> None:
    client = RecordingS3Client()
    client.head_object = _raise_client_error("404")  # type: ignore[method-assign]

    with pytest.raises(ObjectNotFound):
        _adapter(client).head(object_key="original/1688/123/object.jpg")


def test_head_maps_timeout_to_storage_unavailable() -> None:
    client = RecordingS3Client()
    client.head_object = _raise_timeout  # type: ignore[method-assign]

    with pytest.raises(StorageUnavailable):
        _adapter(client).head(object_key="original/1688/123/object.jpg")


def test_head_maps_server_failure_to_storage_unavailable() -> None:
    client = RecordingS3Client()
    client.head_object = _raise_client_error("500")  # type: ignore[method-assign]

    with pytest.raises(StorageUnavailable):
        _adapter(client).head(object_key="original/1688/123/object.jpg")


def test_delete_accepts_one_complete_object_key_only() -> None:
    internal_client = RecordingS3Client()
    public_client = RecordingS3Client()
    storage = _adapter(internal_client, public_client)

    storage.delete_unconfirmed(object_key="original/1688/123/object.jpg")

    assert internal_client.deleted == [
        {"Bucket": "ozon-content-factory", "Key": "original/1688/123/object.jpg"}
    ]
    assert public_client.deleted == []
    assert public_client.presign_call is None
    with pytest.raises(ValueError, match="single complete object key"):
        storage.delete_unconfirmed(object_key="original/1688/123/")
    with pytest.raises(ValueError, match="single complete object key"):
        storage.delete_unconfirmed(object_key="original/1688/*")


def test_delete_maps_precondition_failure_to_object_already_exists() -> None:
    client = RecordingS3Client()
    client.delete_object = _raise_client_error("412")  # type: ignore[method-assign]

    with pytest.raises(ObjectAlreadyExists):
        _adapter(client).delete_unconfirmed(object_key="original/1688/123/object.jpg")


def _raise_client_error(code: str) -> Any:
    def raise_error(**_kwargs: Any) -> None:
        raise ClientError({"Error": {"Code": code}}, "head_object")

    return raise_error


def _raise_timeout(**_kwargs: Any) -> None:
    raise ConnectTimeoutError(endpoint_url="http://minio:9000")


def _presign_with_required_headers(client: Any) -> str:
    return client.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": "ozon-content-factory",
            "Key": "probe/object.bin",
            "ContentType": "application/octet-stream",
            "ChecksumSHA256": "A" * 43 + "=",
            "IfNoneMatch": "*",
        },
        ExpiresIn=60,
        HttpMethod="PUT",
    )


def _presigned_parameter_names(url: str) -> set[str]:
    return set(parse_qs(urlparse(url).query, keep_blank_values=True))


def test_build_container_creates_and_closes_separate_internal_and_public_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    internal_client = RecordingS3Client(
        head_response={
            "ContentLength": 1,
            "ContentType": "image/jpeg",
            "ChecksumSHA256": "A" * 43 + "=",
        }
    )
    public_client = RecordingS3Client()
    created_endpoints: list[str] = []

    def create_client(**kwargs: str) -> RecordingS3Client:
        endpoint_url = kwargs["endpoint_url"]
        created_endpoints.append(endpoint_url)
        if endpoint_url == "http://minio:9000":
            return internal_client
        if endpoint_url == "http://127.0.0.1:9000":
            return public_client
        raise AssertionError(f"unexpected endpoint: {endpoint_url}")

    class Resource:
        def close(self) -> None:
            pass

        def dispose(self) -> None:
            pass

    class RedisFactory:
        @staticmethod
        def from_url(*_args: object, **_kwargs: object) -> Resource:
            return Resource()

    monkeypatch.setattr(container_module, "create_s3_client", create_client)
    monkeypatch.setattr(
        container_module, "create_engine_from_settings", lambda _settings: Resource()
    )
    monkeypatch.setattr(
        container_module, "create_session_factory", lambda _engine: object()
    )
    monkeypatch.setattr(container_module, "Redis", RedisFactory)
    container = container_module.build_container(
        Settings(
            _env_file=None,
            s3_endpoint_url="http://minio:9000",
            s3_public_endpoint_url="http://127.0.0.1:9000",
        )
    )

    container.object_storage.create_presigned_put(
        object_key="original/1688/123/object.jpg",
        content_type="image/jpeg",
        byte_size=1,
        checksum_sha256_base64="A" * 43 + "=",
        expires_seconds=60,
        if_none_match="*",
    )
    container.object_storage.head(object_key="original/1688/123/object.jpg")
    container.object_storage.delete_unconfirmed(
        object_key="original/1688/123/object.jpg"
    )
    container.close()

    assert created_endpoints == ["http://minio:9000", "http://127.0.0.1:9000"]
    assert internal_client.presign_call is None
    assert internal_client.head_call is not None
    assert internal_client.deleted
    assert public_client.presign_call is not None
    assert public_client.head_call is None
    assert public_client.deleted == []
    assert internal_client.close_count == 1
    assert public_client.close_count == 1
