from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.modules.storage.models import UploadBatchStatus
from app.modules.storage.types import MAX_BATCH_BYTES, MAX_FILE_BYTES


class UploadItemDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
    ]
    filename: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    content_type: Literal["image/jpeg", "image/png", "image/webp"]
    byte_size: Annotated[int, Field(ge=1, le=MAX_FILE_BYTES)]
    sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        if any(
            character in {"/", "\\"}
            or ord(character) <= 0x1F
            or 0x7F <= ord(character) <= 0x9F
            for character in value
        ):
            raise ValueError("filename contains a path separator or control character")
        return value


class CreateUploadBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_product_id: Annotated[
        str, StringConstraints(pattern=r"^[0-9]{1,32}$")
    ]
    items: Annotated[list[UploadItemDeclaration], Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def validate_batch(self) -> "CreateUploadBatchRequest":
        client_ids = [item.client_id for item in self.items]
        if len(client_ids) != len(set(client_ids)):
            raise ValueError("client_id values must be unique within a batch")

        content_identities = [(item.sha256, item.content_type) for item in self.items]
        if len(content_identities) != len(set(content_identities)):
            raise ValueError("sha256 and content_type must be unique within a batch")

        total_byte_size = sum(item.byte_size for item in self.items)
        if total_byte_size > MAX_BATCH_BYTES:
            raise ValueError("batch byte size exceeds the permitted maximum")
        return self


class UploadItemPresignResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str
    object_key: str
    checksum_sha256_base64: str
    upload_url: str | None = None
    required_headers: dict[str, str] | None = None
    expires_at: datetime | None = None


class CreateUploadBatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: UUID
    snapshot_id: UUID
    status: UploadBatchStatus
    cleanup_after: datetime
    items: list[UploadItemPresignResponse]
