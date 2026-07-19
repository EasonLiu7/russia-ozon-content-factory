import base64
import hashlib
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import boto3
import pytest
from botocore.config import Config

from app.core.config import Settings
from app.modules.storage.s3 import S3StorageAdapter


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_MINIO_CAPABILITY_TEST") != "true",
    reason="requires the fixed Compose MinIO test environment",
)


def test_fixed_minio_enforces_checksum_and_non_overwrite_and_keeps_bucket_private() -> None:
    settings = Settings()
    client = boto3.client(
        "s3",
        endpoint_url=str(settings.s3_endpoint_url),
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key,
        config=Config(s3={"addressing_style": "path"}),
    )
    bucket = f"minio-capability-{uuid4().hex}"
    object_key = "probe/synthetic.bin"
    invalid_checksum_key = "probe/invalid-checksum.bin"
    payload = b"fixed-minio-capability-probe"
    checksum = base64.b64encode(hashlib.sha256(payload).digest()).decode("ascii")
    storage = S3StorageAdapter(client=client, bucket=bucket)

    client.create_bucket(Bucket=bucket)
    try:
        upload = storage.create_presigned_put(
            object_key=object_key,
            content_type="application/octet-stream",
            byte_size=len(payload),
            checksum_sha256_base64=checksum,
            expires_seconds=60,
            if_none_match="*",
        )
        _put(upload.url, payload, dict(upload.required_headers))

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
    finally:
        client.delete_object(Bucket=bucket, Key=object_key)
        client.delete_object(Bucket=bucket, Key=invalid_checksum_key)
        client.delete_bucket(Bucket=bucket)


def _put(url: str, payload: bytes, headers: dict[str, str]) -> None:
    request = Request(url, data=payload, headers=headers, method="PUT")
    with urlopen(request, timeout=10) as response:
        assert response.status in {200, 201}
