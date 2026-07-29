from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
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


_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class SourceCollectionRule(Base):
    __tablename__ = "source_collection_rules"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_source_collection_rules_account_id"),
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_source_collection_rules_idempotency"
        ),
        ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_source_collection_rules_account"
        ),
        CheckConstraint("version >= 1", name="ck_source_collection_rules_version"),
        Index("ix_source_collection_rules_account_created", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), default=INTERNAL_ORGANIZATION_ID
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    conditions_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class SourceCollectionRun(Base):
    __tablename__ = "source_collection_runs"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_source_collection_runs_account_id"),
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_source_collection_runs_idempotency"
        ),
        ForeignKeyConstraint(
            ["account_id", "rule_id"],
            ["source_collection_rules.account_id", "source_collection_rules.id"],
            name="fk_source_collection_runs_rule",
        ),
        Index("ix_source_collection_runs_account_created", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), default=INTERNAL_ORGANIZATION_ID
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    rule_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    max_items: Mapped[int] = mapped_column(Integer, nullable=False)
    accepted_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    rejected_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

