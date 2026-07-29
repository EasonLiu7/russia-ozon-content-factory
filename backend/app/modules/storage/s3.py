from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol, cast

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from app.modules.storage.types import PresignedUpload, StoredObjectMetadata

S3_CONNECT_TIMEOUT_SECONDS = 5
S3_READ_TIMEOUT_SECONDS = 20
S3_TOTAL_MAX_ATTEMPTS = 2
S3_OPERATION_MAX_BUDGET_SECONDS = 60


class StorageUnavailable(RuntimeError):
    """Raised when the object store cannot provide a reliable response."""


class ObjectNotFound(StorageUnavailable):
    """Raised when an object key does not exist."""


class ObjectAlreadyExists(StorageUnavailable):
    """Raised when a conditional object operation finds an existing object."""


class StorageIntegrityUnavailable(StorageUnavailable):
    """Raised when S3 does not return the server-side integrity metadata required by policy."""


class S3Client(Protocol):
    def generate_presigned_url(
        self,
        operation_name: str,
        *,
        Params: Mapping[str, object],
        ExpiresIn: int,
        HttpMethod: str,
    ) -> str: ...

    def head_object(
        self, *, Bucket: str, Key: str, ChecksumMode: str
    ) -> Mapping[str, object]: ...

    def delete_object(self, *, Bucket: str, Key: str) -> object: ...

    def put_object(
        self,
        *,
        Bucket: str,
        Key: str,
        Body: bytes,
        ContentType: str,
        ChecksumSHA256: str,
        IfNoneMatch: str,
    ) -> Mapping[str, object]: ...


class S3StorageAdapter:
    def __init__(
        self,
        *,
        storage_client: S3Client,
        presign_client: S3Client,
        bucket: str,
    ) -> None:
        self._storage_client = storage_client
        self._presign_client = presign_client
        self._bucket = bucket

    def create_presigned_put(
        self,
        *,
        object_key: str,
        content_type: str,
        byte_size: int,
        checksum_sha256_base64: str,
        expires_seconds: int,
        if_none_match: str,
    ) -> PresignedUpload:
        del byte_size
        if if_none_match != "*":
            raise ValueError("If-None-Match must be the wildcard non-overwrite condition")
        params: dict[str, object] = {
            "Bucket": self._bucket,
            "Key": object_key,
            "ContentType": content_type,
            "ChecksumSHA256": checksum_sha256_base64,
            "IfNoneMatch": "*",
        }
        try:
            url = self._presign_client.generate_presigned_url(
                "put_object", Params=params, ExpiresIn=expires_seconds, HttpMethod="PUT"
            )
        except (BotoCoreError, ClientError) as error:
            raise _storage_error(error) from error
        return PresignedUpload(
            url=url,
            required_headers={
                "Content-Type": content_type,
                "x-amz-checksum-sha256": checksum_sha256_base64,
                "If-None-Match": "*",
            },
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_seconds),
        )

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        try:
            response = self._storage_client.head_object(
                Bucket=self._bucket, Key=object_key, ChecksumMode="ENABLED"
            )
        except (BotoCoreError, ClientError) as error:
            raise _storage_error(error) from error

        content_length = response.get("ContentLength")
        content_type = response.get("ContentType")
        checksum = response.get("ChecksumSHA256")
        if (
            isinstance(content_length, bool)
            or not isinstance(content_length, int)
            or not isinstance(content_type, str)
            or not content_type
            or not isinstance(checksum, str)
            or not checksum
        ):
            raise StorageIntegrityUnavailable(
                "S3 response omitted required server-side object integrity metadata"
            )
        return StoredObjectMetadata(
            byte_size=content_length,
            content_type=content_type,
            checksum_sha256_base64=checksum,
        )

    def put_immutable(
        self,
        *,
        object_key: str,
        body: bytes,
        content_type: str,
        checksum_sha256_base64: str,
        if_none_match: str,
    ) -> None:
        if if_none_match != "*":
            raise ValueError("If-None-Match must be the wildcard non-overwrite condition")
        if not _is_single_complete_object_key(object_key):
            raise ValueError("put requires one single complete object key")
        try:
            response = self._storage_client.put_object(
                Bucket=self._bucket,
                Key=object_key,
                Body=body,
                ContentType=content_type,
                ChecksumSHA256=checksum_sha256_base64,
                IfNoneMatch="*",
            )
        except (BotoCoreError, ClientError) as error:
            raise _storage_error(error) from error
        if response.get("ChecksumSHA256") != checksum_sha256_base64:
            raise StorageIntegrityUnavailable(
                "S3 response did not confirm the requested object checksum"
            )

    def delete_unconfirmed(self, *, object_key: str) -> None:
        if not _is_single_complete_object_key(object_key):
            raise ValueError("delete requires one single complete object key")
        try:
            self._storage_client.delete_object(Bucket=self._bucket, Key=object_key)
        except (BotoCoreError, ClientError) as error:
            raise _storage_error(error) from error


def _is_single_complete_object_key(object_key: str) -> bool:
    return (
        bool(object_key)
        and object_key == object_key.strip()
        and not object_key.endswith("/")
        and "*" not in object_key
        and "?" not in object_key
        and "\x00" not in object_key
    )


def create_s3_client(
    *, endpoint_url: str, region: str, access_key_id: str, secret_access_key: str
) -> S3Client:
    """Construct one bounded S3 client for an explicitly selected endpoint."""
    return cast(
        S3Client,
        boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            config=Config(
                signature_version="s3v4",
                connect_timeout=S3_CONNECT_TIMEOUT_SECONDS,
                read_timeout=S3_READ_TIMEOUT_SECONDS,
                retries={"total_max_attempts": S3_TOTAL_MAX_ATTEMPTS, "mode": "standard"},
                s3={"addressing_style": "path"},
            ),
        ),
    )


def _storage_error(error: BotoCoreError | ClientError) -> StorageUnavailable:
    if isinstance(error, ClientError):
        response: Mapping[str, Any] = error.response
        error_details = response.get("Error")
        metadata = response.get("ResponseMetadata")
        code = ""
        if isinstance(error_details, Mapping):
            code = str(error_details.get("Code", ""))
        status = metadata.get("HTTPStatusCode") if isinstance(metadata, Mapping) else None
        if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
            return ObjectNotFound("object does not exist")
        if code in {"412", "PreconditionFailed"} or status == 412:
            return ObjectAlreadyExists("conditional object operation was not accepted")
    return StorageUnavailable("S3 storage is unavailable")
