from dataclasses import dataclass
from datetime import datetime
import re
from typing import Mapping, Protocol
from uuid import UUID


ALLOWED_CONTENT_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_BATCH_FILES = 200
MAX_BATCH_BYTES = 2 * 1024 * 1024 * 1024
MAX_PENDING_ACCOUNT_BYTES = 10 * 1024 * 1024 * 1024
MAX_PRESIGN_SECONDS = 900
UNCONFIRMED_RETENTION_DAYS = 7

_SUPPLIER_PRODUCT_ID_PATTERN = re.compile(r"^[0-9]{1,32}$")
_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


class InvalidUploadDeclaration(ValueError):
    """Raised when a client declaration cannot produce a safe object key."""


@dataclass(frozen=True, slots=True)
class PresignedUpload:
    url: str
    required_headers: Mapping[str, str]
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class StoredObjectMetadata:
    byte_size: int
    content_type: str
    checksum_sha256_base64: str


class PresignedUploadSigner(Protocol):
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
        pass


class ObjectStorage(PresignedUploadSigner, Protocol):
    def put_immutable(
        self,
        *,
        object_key: str,
        body: bytes,
        content_type: str,
        checksum_sha256_base64: str,
        if_none_match: str,
    ) -> None:
        pass

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        pass

    def delete_unconfirmed(self, *, object_key: str) -> None:
        pass


def original_object_key(
    *,
    organization_id: UUID,
    supplier_product_id: str,
    snapshot_id: UUID,
    sha256: str,
    content_type: str,
) -> str:
    """Build the only permitted content-addressed key for an original image."""
    if not _SUPPLIER_PRODUCT_ID_PATTERN.fullmatch(supplier_product_id):
        raise InvalidUploadDeclaration("supplier product ID must be a 1688 numeric identifier")
    if not isinstance(snapshot_id, UUID):
        raise InvalidUploadDeclaration("snapshot ID must be a UUID")
    if not isinstance(organization_id, UUID):
        raise InvalidUploadDeclaration("organization ID must be a UUID")
    if not _SHA256_PATTERN.fullmatch(sha256):
        raise InvalidUploadDeclaration("SHA-256 must be 64 lowercase hexadecimal characters")
    try:
        extension = ALLOWED_CONTENT_TYPES[content_type]
    except KeyError as error:
        raise InvalidUploadDeclaration("content type is not supported for original uploads") from error
    return (
        f"organizations/{organization_id}/original/1688/"
        f"{supplier_product_id}/{snapshot_id}/{sha256}.{extension}"
    )
