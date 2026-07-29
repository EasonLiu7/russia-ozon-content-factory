from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID
from app.modules.imports.enums import ImportJobStatus, OutboxStatus


_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


def _enum_type(enum_class: type[StrEnum]) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=False,
        values_callable=lambda values: [item.value for item in values],
    )


class ImportJob(Base):
    __tablename__ = "import_jobs"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_import_jobs_account_id"),
        UniqueConstraint(
            "organization_id",
            "account_id",
            "idempotency_key",
            name="uq_import_jobs_org_account_idempotency",
        ),
        UniqueConstraint(
            "account_id", "upload_batch_id", name="uq_import_jobs_account_upload_batch"
        ),
        CheckConstraint("manifest_schema_version = '1.1'", name="ck_import_jobs_schema_version"),
        CheckConstraint(
            "status IN ('UPLOADING', 'READY_TO_CONFIRM', 'QUEUED', 'VALIDATING', "
            "'SPLITTING_SKUS', 'SUCCEEDED', 'FAILED_RETRYABLE', 'FAILED_BLOCKED')",
            name="ck_import_jobs_status",
        ),
        CheckConstraint("attempt_count BETWEEN 0 AND 3", name="ck_import_jobs_attempt_count"),
        CheckConstraint("row_version >= 1", name="ck_import_jobs_row_version"),
        CheckConstraint(
            "(snapshot_id IS NULL AND snapshot_reused IS NULL) OR "
            "(snapshot_id IS NOT NULL AND snapshot_reused IS NOT NULL)",
            name="ck_import_jobs_snapshot_reused",
        ),
        CheckConstraint(
            "(status = 'SUCCEEDED' AND snapshot_id IS NOT NULL AND completed_at IS NOT NULL "
            "AND last_error_code IS NULL AND next_retry_at IS NULL) OR "
            "(status = 'FAILED_BLOCKED' AND completed_at IS NOT NULL "
            "AND last_error_code IS NOT NULL AND next_retry_at IS NULL) OR "
            "(status = 'FAILED_RETRYABLE' AND completed_at IS NULL "
            "AND last_error_code IS NOT NULL AND next_retry_at IS NOT NULL) OR "
            "(status NOT IN ('SUCCEEDED', 'FAILED_BLOCKED', 'FAILED_RETRYABLE') "
            "AND completed_at IS NULL AND next_retry_at IS NULL)",
            name="ck_import_jobs_status_result",
        ),
        CheckConstraint(
            "(processing_lease_until IS NULL AND heartbeat_at IS NULL) OR "
            "(processing_lease_until IS NOT NULL AND heartbeat_at IS NOT NULL "
            "AND heartbeat_at <= processing_lease_until)",
            name="ck_import_jobs_processing_lease",
        ),
        CheckConstraint(
            "request_digest ~ '^[0-9a-f]{64}$'", name="ck_import_jobs_request_digest"
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "manifest_semantic_digest ~ '^[0-9a-f]{64}$'",
            name="ck_import_jobs_manifest_semantic_digest",
        ).ddl_if(dialect="postgresql"),
        ForeignKeyConstraint(
            ["account_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.id"],
            name="fk_import_jobs_account_snapshot",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "upload_batch_id"],
            ["upload_batches.account_id", "upload_batches.id"],
            name="fk_import_jobs_account_upload_batch",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "catalog_attempt_id"],
            ["capture_attempts.account_id", "capture_attempts.id"],
            name="fk_import_jobs_account_catalog_attempt",
            ondelete="RESTRICT",
        ),
        Index("ix_import_jobs_account_status_created_at", "account_id", "status", "created_at"),
        Index("ix_import_jobs_retry", "status", "next_retry_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    upload_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_schema_version: Mapped[str] = mapped_column(String(8), nullable=False, default="1.1")
    manifest_semantic_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    status: Mapped[ImportJobStatus] = mapped_column(
        _enum_type(ImportJobStatus), nullable=False, default=ImportJobStatus.UPLOADING
    )
    snapshot_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    snapshot_reused: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    catalog_attempt_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ImportJobTransition(Base):
    __tablename__ = "import_job_transitions"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        CheckConstraint(
            "from_status IS NULL OR from_status IN "
            "('UPLOADING', 'READY_TO_CONFIRM', 'QUEUED', 'VALIDATING', 'SPLITTING_SKUS', "
            "'SUCCEEDED', 'FAILED_RETRYABLE', 'FAILED_BLOCKED')",
            name="ck_import_job_transitions_from_status",
        ),
        CheckConstraint(
            "to_status IN ('UPLOADING', 'READY_TO_CONFIRM', 'QUEUED', 'VALIDATING', "
            "'SPLITTING_SKUS', 'SUCCEEDED', 'FAILED_RETRYABLE', 'FAILED_BLOCKED')",
            name="ck_import_job_transitions_to_status",
        ),
        CheckConstraint(
            "length(trim(reason_code)) > 0", name="ck_import_job_transitions_reason_code"
        ),
        CheckConstraint(
            "attempt_number BETWEEN 0 AND 3", name="ck_import_job_transitions_attempt_number"
        ),
        ForeignKeyConstraint(
            ["account_id", "import_job_id"],
            ["import_jobs.account_id", "import_jobs.id"],
            name="fk_import_job_transitions_account_job",
            ondelete="RESTRICT",
        ),
        Index("ix_import_job_transitions_job_created_at", "import_job_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    import_job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    from_status: Mapped[ImportJobStatus | None] = mapped_column(
        _enum_type(ImportJobStatus), nullable=True
    )
    to_status: Mapped[ImportJobStatus] = mapped_column(_enum_type(ImportJobStatus), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(120), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ImportDispatchOutbox(Base):
    __tablename__ = "import_dispatch_outbox"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "import_job_id", "dispatch_generation", name="uq_import_dispatch_outbox_job_generation"
        ),
        UniqueConstraint("task_id", name="uq_import_dispatch_outbox_task_id"),
        CheckConstraint(
            "status IN ('PENDING', 'CLAIMED', 'SENT')", name="ck_import_dispatch_outbox_status"
        ),
        CheckConstraint("dispatch_generation >= 1", name="ck_import_dispatch_outbox_generation"),
        CheckConstraint("attempt_count >= 0", name="ck_import_dispatch_outbox_attempt_count"),
        CheckConstraint(
            "(status = 'PENDING' AND claim_token IS NULL AND lease_until IS NULL "
            "AND sent_at IS NULL) OR "
            "(status = 'CLAIMED' AND claim_token IS NOT NULL AND lease_until IS NOT NULL "
            "AND sent_at IS NULL) OR "
            "(status = 'SENT' AND claim_token IS NULL AND lease_until IS NULL "
            "AND sent_at IS NOT NULL)",
            name="ck_import_dispatch_outbox_status_fields",
        ),
        ForeignKeyConstraint(
            ["account_id", "import_job_id"],
            ["import_jobs.account_id", "import_jobs.id"],
            name="fk_import_dispatch_outbox_account_job",
            ondelete="RESTRICT",
        ),
        Index("ix_import_dispatch_outbox_status_created_at", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    import_job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    dispatch_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    task_id: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[OutboxStatus] = mapped_column(
        _enum_type(OutboxStatus), nullable=False, default=OutboxStatus.PENDING
    )
    claim_token: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
