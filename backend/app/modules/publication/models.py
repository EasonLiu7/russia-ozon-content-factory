from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

_JSON = JSON().with_variant(JSONB(), "postgresql")


class PublicationDryRun(Base):
    __tablename__ = "publication_dry_runs"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_publication_dry_runs_idempotency"
        ),
        CheckConstraint("platform IN ('OZON')", name="ck_publication_dry_runs_platform"),
        CheckConstraint("status IN ('READY', 'BLOCKED')", name="ck_publication_dry_runs_status"),
        Index(
            "ix_publication_dry_runs_product_created",
            "account_id",
            "source_product_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    content_package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform: Mapped[str] = mapped_column(String(24), nullable=False)
    store_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    category_id: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(_JSON, nullable=False)
    validation_json: Mapped[list[dict[str, str]]] = mapped_column(_JSON, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
