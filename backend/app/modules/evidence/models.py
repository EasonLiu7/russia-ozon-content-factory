from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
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
from app.modules.evidence.enums import FactDecisionAction, FactScope, FactStatus
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


def _enum_type(enum_class: type[StrEnum]) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=False,
        values_callable=lambda values: [item.value for item in values],
    )


class ProductFact(Base):
    __tablename__ = "product_facts"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_product_facts_account_id"),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_product_facts_account_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_product_facts_account_product_sku",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(scope = 'PRODUCT' AND sku_id IS NULL) OR "
            "(scope = 'SKU' AND sku_id IS NOT NULL)",
            name="ck_product_facts_scope",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_product_facts_confidence"),
        CheckConstraint("row_version >= 1", name="ck_product_facts_row_version"),
        Index(
            "ix_product_facts_product_group",
            "account_id",
            "source_product_id",
            "fact_key",
            "sku_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sku_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    fact_key: Mapped[str] = mapped_column(String(120), nullable=False)
    value_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_value: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    scope: Mapped[FactScope] = mapped_column(_enum_type(FactScope), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    source_ref: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    high_risk: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    status: Mapped[FactStatus] = mapped_column(
        _enum_type(FactStatus), nullable=False, default=FactStatus.PENDING
    )
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class FactCreateCommand(Base):
    __tablename__ = "fact_create_commands"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "idempotency_key", name="uq_fact_commands_account_idempotency"
        ),
        ForeignKeyConstraint(
            ["account_id", "fact_id"],
            ["product_facts.account_id", "product_facts.id"],
            name="fk_fact_commands_account_fact",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    fact_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FactDecision(Base):
    __tablename__ = "fact_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "fact_id"],
            ["product_facts.account_id", "product_facts.id"],
            name="fk_fact_decisions_account_fact",
            ondelete="RESTRICT",
        ),
        Index("ix_fact_decisions_fact_created", "fact_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    fact_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[FactDecisionAction] = mapped_column(
        _enum_type(FactDecisionAction), nullable=False
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    before_version: Mapped[int] = mapped_column(Integer, nullable=False)
    after_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class FactPackage(Base):
    __tablename__ = "fact_packages"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "source_product_id", "version",
            name="uq_fact_packages_product_version",
        ),
        UniqueConstraint(
            "account_id", "idempotency_key",
            name="uq_fact_packages_account_idempotency",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_fact_packages_account_product",
            ondelete="RESTRICT",
        ),
        Index("ix_fact_packages_product_created", "source_product_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

