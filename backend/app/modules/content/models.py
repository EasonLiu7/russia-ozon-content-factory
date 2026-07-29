from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID

_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class ContentDraft(Base):
    __tablename__ = "content_drafts"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "source_product_id", "version", name="uq_content_drafts_product_version"
        ),
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_content_drafts_account_idempotency"
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_content_drafts_account_product",
        ),
        ForeignKeyConstraint(
            ["fact_package_id"], ["fact_packages.id"], name="fk_content_drafts_fact_package"
        ),
        CheckConstraint("version >= 1", name="ck_content_drafts_version"),
        CheckConstraint("row_version >= 1", name="ck_content_drafts_row_version"),
        Index("ix_content_drafts_product_created", "account_id", "source_product_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), default=INTERNAL_ORGANIZATION_ID
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    fact_package_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    fact_package_version: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="ru-RU")
    provider_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    bullets_json: Mapped[list[str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    specifications_json: Mapped[dict[str, str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    blockers_json: Mapped[list[str]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    row_version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ContentReview(Base):
    __tablename__ = "content_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "content_draft_id"],
            ["content_drafts.account_id", "content_drafts.id"],
            name="fk_content_reviews_account_draft",
        ),
        Index("ix_content_reviews_draft_created", "content_draft_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), default=INTERNAL_ORGANIZATION_ID
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    content_draft_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    quality_findings_json: Mapped[list[dict[str, str]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False
    )
    before_version: Mapped[int] = mapped_column(Integer, nullable=False)
    after_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reviewed_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ContentPackage(Base):
    __tablename__ = "content_packages"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_content_packages_account_id"),
        UniqueConstraint(
            "account_id", "content_draft_id", name="uq_content_packages_account_draft"
        ),
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_content_packages_account_idempotency"
        ),
        ForeignKeyConstraint(
            ["account_id", "content_draft_id"],
            ["content_drafts.account_id", "content_drafts.id"],
            name="fk_content_packages_account_draft",
        ),
        Index("ix_content_packages_product_created", "account_id", "source_product_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), default=INTERNAL_ORGANIZATION_ID
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    content_draft_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    content_draft_version: Mapped[int] = mapped_column(Integer, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    frozen_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

