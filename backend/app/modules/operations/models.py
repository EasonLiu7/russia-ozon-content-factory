from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class SyncRunStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    CANCELLED = "CANCELLED"


class WarehouseStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    UNKNOWN = "UNKNOWN"


def _store_scope_constraints(table_name: str) -> tuple[ForeignKeyConstraint, ...]:
    return (
        ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name=f"fk_{table_name}_business_space_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["store_id", "organization_id", "business_space_id"],
            ["stores.id", "stores.organization_id", "stores.business_space_id"],
            name=f"fk_{table_name}_store_scope",
            ondelete="RESTRICT",
        ),
    )


class StorePlatformIdentity(Base):
    __tablename__ = "store_platform_identities"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            "store_id",
            name="uq_store_platform_identities_id_scope",
        ),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "market_code",
            "site_code",
            name="uq_store_platform_identities_market",
        ),
        CheckConstraint(
            "length(currency_code) = 3",
            name="ck_store_platform_identities_currency",
        ),
        Index(
            "ix_store_platform_identities_scope",
            "organization_id",
            "business_space_id",
            "platform_code",
            "market_code",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    market_code: Mapped[str] = mapped_column(String(40), nullable=False)
    site_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_seller_id: Mapped[str | None] = mapped_column(String(160))
    external_store_id: Mapped[str | None] = mapped_column(String(160))
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformWarehouse(Base):
    __tablename__ = "platform_warehouses"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_warehouse_id",
            name="uq_platform_warehouses_external_id",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'UNKNOWN')",
            name="ck_platform_warehouses_status",
        ),
        Index(
            "ix_platform_warehouses_scope",
            "organization_id",
            "business_space_id",
            "store_id",
            "status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_warehouse_id: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    warehouse_type: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=WarehouseStatus.UNKNOWN
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformSyncRun(Base):
    __tablename__ = "platform_sync_runs"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            "store_id",
            name="uq_platform_sync_runs_id_scope",
        ),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "idempotency_key",
            name="uq_platform_sync_runs_idempotency",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'PARTIAL', 'CANCELLED')",
            name="ck_platform_sync_runs_status",
        ),
        CheckConstraint("mode IN ('READ_ONLY')", name="ck_platform_sync_runs_mode"),
        CheckConstraint(
            "items_received >= 0 AND items_upserted >= 0 "
            "AND items_rejected >= 0 AND retry_count >= 0",
            name="ck_platform_sync_runs_counts",
        ),
        Index(
            "ix_platform_sync_runs_scope_started",
            "organization_id",
            "business_space_id",
            "store_id",
            "resource_type",
            "started_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="READ_ONLY", server_default="READ_ONLY"
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=SyncRunStatus.PENDING,
        server_default="PENDING",
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    cursor_before_sha256: Mapped[str | None] = mapped_column(String(64))
    cursor_after_sha256: Mapped[str | None] = mapped_column(String(64))
    items_received: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    items_upserted: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    items_rejected: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    retryable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    safe_error_code: Mapped[str | None] = mapped_column(String(80))
    error_detail_sha256: Mapped[str | None] = mapped_column(String(64))
    requested_by_account_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PlatformSyncCheckpoint(Base):
    __tablename__ = "platform_sync_checkpoints"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        ForeignKeyConstraint(
            [
                "last_successful_run_id",
                "organization_id",
                "business_space_id",
                "store_id",
            ],
            [
                "platform_sync_runs.id",
                "platform_sync_runs.organization_id",
                "platform_sync_runs.business_space_id",
                "platform_sync_runs.store_id",
            ],
            name="fk_platform_sync_checkpoints_last_run_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "resource_type",
            name="uq_platform_sync_checkpoints_resource",
        ),
        Index(
            "ix_platform_sync_checkpoints_freshness",
            "organization_id",
            "business_space_id",
            "store_id",
            "updated_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    cursor_state_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    cursor_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    watermark_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_successful_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformRawSnapshot(Base):
    __tablename__ = "platform_raw_snapshots"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        ForeignKeyConstraint(
            ["sync_run_id", "organization_id", "business_space_id", "store_id"],
            [
                "platform_sync_runs.id",
                "platform_sync_runs.organization_id",
                "platform_sync_runs.business_space_id",
                "platform_sync_runs.store_id",
            ],
            name="fk_platform_raw_snapshots_sync_run_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "sync_run_id",
            "resource_type",
            "external_object_id",
            "payload_sha256",
            name="uq_platform_raw_snapshots_idempotency",
        ),
        Index(
            "ix_platform_raw_snapshots_object_observed",
            "organization_id",
            "store_id",
            "resource_type",
            "external_object_id",
            "observed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sync_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    external_object_id: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_json: Mapped[dict[str, object] | list[object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False
    )
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PlatformProduct(Base):
    __tablename__ = "platform_products"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        ForeignKeyConstraint(
            [
                "last_sync_run_id",
                "organization_id",
                "business_space_id",
                "store_id",
            ],
            [
                "platform_sync_runs.id",
                "platform_sync_runs.organization_id",
                "platform_sync_runs.business_space_id",
                "platform_sync_runs.store_id",
            ],
            name="fk_platform_products_last_sync_run_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            "store_id",
            name="uq_platform_products_id_scope",
        ),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_product_id",
            name="uq_platform_products_external_id",
        ),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_offer_id",
            name="uq_platform_products_offer_id",
        ),
        Index(
            "ix_platform_products_scope_moderation",
            "organization_id",
            "business_space_id",
            "store_id",
            "moderation_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_product_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_offer_id: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(1000), nullable=False)
    description_category_id: Mapped[str | None] = mapped_column(String(160))
    type_id: Mapped[str | None] = mapped_column(String(160))
    visibility: Mapped[str | None] = mapped_column(String(80))
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    moderation_status: Mapped[str | None] = mapped_column(String(80))
    moderation_message: Mapped[str | None] = mapped_column(String(1000))
    barcodes_json: Mapped[list[str]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    attributes_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    media_json: Mapped[list[str]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_sync_run_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformProductVariant(Base):
    __tablename__ = "platform_product_variants"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        ForeignKeyConstraint(
            ["platform_product_id", "organization_id", "business_space_id", "store_id"],
            [
                "platform_products.id",
                "platform_products.organization_id",
                "platform_products.business_space_id",
                "platform_products.store_id",
            ],
            name="fk_platform_product_variants_product_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_sku_id",
            name="uq_platform_product_variants_external_sku",
        ),
        Index(
            "ix_platform_product_variants_product",
            "organization_id",
            "business_space_id",
            "store_id",
            "platform_product_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_sku_id: Mapped[str] = mapped_column(String(160), nullable=False)
    variant_kind: Mapped[str | None] = mapped_column(String(80))
    source_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformProductPrice(Base):
    __tablename__ = "platform_product_prices"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_product_id",
            name="uq_platform_product_prices_external_id",
        ),
        Index(
            "ix_platform_product_prices_scope",
            "organization_id",
            "business_space_id",
            "store_id",
            "observed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_product_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_offer_id: Mapped[str | None] = mapped_column(String(220))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    retail_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    marketing_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    old_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    min_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    commissions_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    marketing_actions_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformInventoryBalance(Base):
    __tablename__ = "platform_inventory_balances"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_product_id",
            "external_sku_id",
            "stock_type",
            name="uq_platform_inventory_balances_identity",
        ),
        CheckConstraint(
            "present_quantity >= 0 AND reserved_quantity >= 0",
            name="ck_platform_inventory_balances_quantities",
        ),
        Index(
            "ix_platform_inventory_balances_scope",
            "organization_id",
            "business_space_id",
            "store_id",
            "observed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_product_id: Mapped[str] = mapped_column(String(160), nullable=False)
    external_offer_id: Mapped[str | None] = mapped_column(String(220))
    external_sku_id: Mapped[str] = mapped_column(String(160), nullable=False)
    stock_type: Mapped[str] = mapped_column(String(40), nullable=False)
    present_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformPromotion(Base):
    __tablename__ = "platform_promotions"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_action_id",
            name="uq_platform_promotions_external_id",
        ),
        Index(
            "ix_platform_promotions_scope",
            "organization_id",
            "business_space_id",
            "store_id",
            "ends_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_action_id: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    participating_products_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    potential_products_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    details_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformOrder(Base):
    __tablename__ = "platform_orders"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_posting_number",
            name="uq_platform_orders_posting",
        ),
        Index(
            "ix_platform_orders_scope_status",
            "organization_id",
            "business_space_id",
            "store_id",
            "status",
            "observed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_posting_number: Mapped[str] = mapped_column(String(180), nullable=False)
    external_order_id: Mapped[str | None] = mapped_column(String(180))
    fulfillment_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(80), nullable=False)
    substatus: Mapped[str | None] = mapped_column(String(100))
    cancellation_reason: Mapped[str | None] = mapped_column(String(500))
    in_process_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    products_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    financial_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformReturnCase(Base):
    __tablename__ = "platform_return_cases"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_return_id",
            name="uq_platform_return_cases_external_id",
        ),
        Index(
            "ix_platform_return_cases_scope_status",
            "organization_id",
            "business_space_id",
            "store_id",
            "status",
            "observed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_return_id: Mapped[str] = mapped_column(String(180), nullable=False)
    external_posting_number: Mapped[str | None] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(100), nullable=False)
    return_reason: Mapped[str | None] = mapped_column(String(500))
    return_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    details_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformFinanceTransaction(Base):
    __tablename__ = "platform_finance_transactions"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id", "store_id", "platform_code",
            "external_operation_id", name="uq_platform_finance_transactions_operation",
        ),
        Index(
            "ix_platform_finance_transactions_scope_time",
            "organization_id", "business_space_id", "store_id", "operation_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    external_operation_id: Mapped[str] = mapped_column(String(180), nullable=False)
    external_posting_number: Mapped[str | None] = mapped_column(String(180))
    operation_type: Mapped[str] = mapped_column(String(160), nullable=False)
    operation_name: Mapped[str | None] = mapped_column(String(300))
    transaction_type: Mapped[str | None] = mapped_column(String(80))
    accruals_for_sale: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    sale_commission: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    services_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    items_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=list
    )
    operation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlatformCashFlow(Base):
    __tablename__ = "platform_cash_flows"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id", "store_id", "platform_code",
            "period_key", name="uq_platform_cash_flows_period",
        ),
        Index(
            "ix_platform_cash_flows_scope_period",
            "organization_id", "business_space_id", "store_id", "period_key",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    period_key: Mapped[str] = mapped_column(String(100), nullable=False)
    currency_code: Mapped[str | None] = mapped_column(String(3))
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    closing_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    income: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    expense: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    details_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PlatformInsightObservation(Base):
    """A normalized, read-only observation from optional Ozon insight APIs."""

    __tablename__ = "platform_insight_observations"
    __table_args__ = (
        *_store_scope_constraints(__tablename__),
        UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "source_type",
            "external_key",
            name="uq_platform_insight_observations_key",
        ),
        Index(
            "ix_platform_insight_observations_scope_source",
            "organization_id",
            "business_space_id",
            "store_id",
            "source_type",
            "observed_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    store_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    external_key: Mapped[str] = mapped_column(String(200), nullable=False)
    label: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str | None] = mapped_column(String(80))
    numeric_value: Mapped[Decimal | None] = mapped_column(Numeric(24, 4))
    details_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AutomationSuggestion(Base):
    __tablename__ = "automation_suggestions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name="fk_automation_suggestions_business_space_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_automation_suggestions_id_scope",
        ),
        UniqueConstraint(
            "organization_id",
            "business_space_id",
            "suggestion_key",
            name="uq_automation_suggestions_key",
        ),
        CheckConstraint(
            "status IN ('PROPOSED', 'APPROVED', 'REJECTED', 'EXPIRED')",
            name="ck_automation_suggestions_status",
        ),
        Index(
            "ix_automation_suggestions_scope_status",
            "organization_id",
            "business_space_id",
            "status",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    suggestion_key: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    rationale: Mapped[str] = mapped_column(String(1200), nullable=False)
    proposed_action: Mapped[str] = mapped_column(String(1200), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PROPOSED", server_default="PROPOSED"
    )
    source_json: Mapped[dict[str, object]] = mapped_column(
        _JSON_DOCUMENT, nullable=False, default=dict
    )
    external_write: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    execution_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AutomationSuggestionDecision(Base):
    __tablename__ = "automation_suggestion_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name="fk_automation_suggestion_decisions_business_space_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["suggestion_id", "organization_id", "business_space_id"],
            [
                "automation_suggestions.id",
                "automation_suggestions.organization_id",
                "automation_suggestions.business_space_id",
            ],
            name="fk_automation_suggestion_decisions_suggestion_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_automation_suggestion_decisions_idempotency",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    suggestion_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(1000))
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    decided_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_write: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
