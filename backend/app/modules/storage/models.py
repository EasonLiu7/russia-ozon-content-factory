from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


class UploadBatchStatus(StrEnum):
    OPEN = "open"
    PARTIALLY_UPLOADED = "partially_uploaded"
    READY_TO_CONFIRM = "ready_to_confirm"
    CONFIRMED = "confirmed"
    BLOCKED = "blocked"
    EXPIRED = "expired"


class UploadItemStatus(StrEnum):
    PENDING = "pending"
    UPLOADED = "uploaded"
    CONFIRMED = "confirmed"
    FAILED_INTEGRITY = "failed_integrity"
    EXPIRED = "expired"
    CLEANUP_PENDING = "cleanup_pending"
    CLEANED = "cleaned"


_UPLOAD_BATCH_STATUS_TYPE = Enum(
    UploadBatchStatus,
    native_enum=False,
    create_constraint=False,
    values_callable=lambda enum_class: [item.value for item in enum_class],
)
_UPLOAD_ITEM_STATUS_TYPE = Enum(
    UploadItemStatus,
    native_enum=False,
    create_constraint=False,
    values_callable=lambda enum_class: [item.value for item in enum_class],
)
_POSTGRESQL_SHA256_CHECK = CheckConstraint(
    "sha256_hex ~ '^[0-9a-f]{64}$'", name="ck_upload_items_sha256_hex"
).ddl_if(dialect="postgresql")


class UploadBatch(Base):
    __tablename__ = "upload_batches"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint("snapshot_id", name="uq_upload_batches_snapshot_id"),
        UniqueConstraint(
            "organization_id",
            "account_id",
            "idempotency_key",
            name="uq_upload_batches_org_account_idempotency",
        ),
        CheckConstraint("source_platform = '1688'", name="ck_upload_batches_source_platform"),
        CheckConstraint("item_count BETWEEN 1 AND 200", name="ck_upload_batches_item_count"),
        CheckConstraint(
            "total_byte_size BETWEEN 1 AND 2147483648", name="ck_upload_batches_total_byte_size"
        ),
        CheckConstraint(
            "status IN ('open', 'partially_uploaded', 'ready_to_confirm', "
            "'confirmed', 'blocked', 'expired')",
            name="ck_upload_batches_status",
        ),
        CheckConstraint("cleanup_after > created_at", name="ck_upload_batches_cleanup_after"),
        Index("ix_upload_batches_account_status_cleanup_after", "account_id", "status", "cleanup_after"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    source_platform: Mapped[str] = mapped_column(String(4), nullable=False, default="1688")
    supplier_product_id: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[UploadBatchStatus] = mapped_column(
        _UPLOAD_BATCH_STATUS_TYPE, nullable=False, default=UploadBatchStatus.OPEN
    )
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cleanup_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    items: Mapped[list[UploadItem]] = relationship(back_populates="batch")


class UploadItem(Base):
    __tablename__ = "upload_items"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint("object_key", name="uq_upload_items_object_key"),
        UniqueConstraint("batch_id", "client_id", name="uq_upload_items_batch_client"),
        CheckConstraint(
            "content_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_upload_items_content_type",
        ),
        CheckConstraint("byte_size BETWEEN 1 AND 52428800", name="ck_upload_items_byte_size"),
        _POSTGRESQL_SHA256_CHECK,
        CheckConstraint(
            "status IN ('pending', 'uploaded', 'confirmed', 'failed_integrity', "
            "'expired', 'cleanup_pending', 'cleaned')",
            name="ck_upload_items_status",
        ),
        CheckConstraint("cleanup_attempts >= 0", name="ck_upload_items_cleanup_attempts"),
        CheckConstraint(
            "(cleanup_claimed_at IS NULL AND cleanup_claim_token IS NULL) OR "
            "(cleanup_claimed_at IS NOT NULL AND cleanup_claim_token IS NOT NULL)",
            name="ck_upload_items_cleanup_claim_pair",
        ),
        CheckConstraint(
            "length(original_filename) BETWEEN 1 AND 255", name="ck_upload_items_original_filename"
        ),
        Index("ix_upload_items_batch_status", "batch_id", "status"),
        Index(
            "ix_upload_items_cleanup_claim",
            "status",
            "cleanup_claimed_at",
            "cleanup_attempts",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("upload_batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    client_id: Mapped[str] = mapped_column(String(128), nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    checksum_sha256_base64: Mapped[str] = mapped_column(String(44), nullable=False)
    status: Mapped[UploadItemStatus] = mapped_column(
        _UPLOAD_ITEM_STATUS_TYPE, nullable=False, default=UploadItemStatus.PENDING
    )
    presign_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cleanup_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    cleanup_claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cleanup_claim_token: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    batch: Mapped[UploadBatch] = relationship(back_populates="items")
