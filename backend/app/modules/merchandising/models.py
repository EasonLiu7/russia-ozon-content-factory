from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


class MasterProduct(Base):
    __tablename__ = "master_products"
    __table_args__ = (
        UniqueConstraint("organization_id", "business_space_id", "product_code", name="uq_master_products_scope_code"),
        Index("ix_master_products_scope_status", "organization_id", "business_space_id", "status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("business_spaces.id"), nullable=False)
    product_code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(160))
    default_language: Mapped[str] = mapped_column(String(16), default="zh-CN", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="DRAFT", nullable=False)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    automation_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    assignee_account_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"))
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class MasterVariant(Base):
    __tablename__ = "master_variants"
    __table_args__ = (
        UniqueConstraint("organization_id", "business_space_id", "sku_code", name="uq_master_variants_scope_sku"),
        Index("ix_master_variants_product", "product_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_products.id"), nullable=False)
    sku_code: Mapped[str] = mapped_column(String(100), nullable=False)
    option_values_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProductRevision(Base):
    __tablename__ = "product_revisions"
    __table_args__ = (Index("ix_product_revisions_product_created", "product_id", "created_at"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_products.id"), nullable=False)
    revision_type: Mapped[str] = mapped_column(String(40), nullable=False)
    snapshot_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    actor_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProductSource(Base):
    __tablename__ = "product_sources"
    __table_args__ = (
        UniqueConstraint("organization_id", "business_space_id", "source_type", "external_id", name="uq_product_sources_external"),
        Index("ix_product_sources_product", "product_id", "is_primary"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_products.id"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    supplier_name: Mapped[str | None] = mapped_column(String(240))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    currency: Mapped[str] = mapped_column(String(8), default="CNY", nullable=False)
    source_snapshot_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    business_data_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ProductSourceRevision(Base):
    __tablename__ = "product_source_revisions"
    __table_args__ = (
        UniqueConstraint("source_id", "version", name="uq_product_source_revisions_version"),
        Index("ix_product_source_revisions_source_created", "source_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("product_sources.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    actor_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlatformMapping(Base):
    __tablename__ = "platform_mappings"
    __table_args__ = (
        UniqueConstraint("organization_id", "business_space_id", "product_id", "platform", name="uq_platform_mappings_product"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_products.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    category_id: Mapped[str] = mapped_column(String(120), nullable=False)
    type_id: Mapped[str | None] = mapped_column(String(120))
    attributes_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    packaging_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    compliance_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    rule_version: Mapped[str] = mapped_column(String(40), default="manual-v1", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PricingQuote(Base):
    __tablename__ = "pricing_quotes"
    __table_args__ = (Index("ix_pricing_quotes_variant_created", "variant_id", "created_at"),)
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    variant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_variants.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    recommended_price: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    calculation_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PricingPolicy(Base):
    __tablename__ = "pricing_policies"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "business_space_id",
            "platform",
            name="uq_pricing_policies_scope_platform",
        ),
        Index("ix_pricing_policies_scope", "organization_id", "business_space_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    settings_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ShippingRate(Base):
    __tablename__ = "pricing_shipping_rates"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "business_space_id",
            "platform",
            "route_code",
            name="uq_pricing_shipping_rates_scope_route",
        ),
        Index("ix_pricing_shipping_rates_scope", "organization_id", "business_space_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    route_code: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    settings_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PricingOverride(Base):
    __tablename__ = "pricing_overrides"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "business_space_id",
            "variant_id",
            "platform",
            name="uq_pricing_overrides_variant_platform",
        ),
        Index("ix_pricing_overrides_variant", "variant_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    variant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_variants.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    settings_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class ListingReadyPackage(Base):
    __tablename__ = "listing_ready_packages"
    __table_args__ = (
        UniqueConstraint("organization_id", "business_space_id", "digest", name="uq_listing_ready_packages_digest"),
        Index("ix_listing_packages_product_status", "product_id", "status"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("master_products.id"), nullable=False)
    platform: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    payload_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    validation_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    dependency_snapshot_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProductProductionJob(Base):
    __tablename__ = "product_production_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "business_space_id", "idempotency_key", name="uq_product_production_jobs_idempotency"),
        Index("ix_product_production_jobs_scope_created", "organization_id", "business_space_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    business_space_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    parameters_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    requested_count: Mapped[int] = mapped_column(Integer, nullable=False)
    succeeded_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    actor_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductProductionJobItem(Base):
    __tablename__ = "product_production_job_items"
    __table_args__ = (
        UniqueConstraint("job_id", "sequence", name="uq_product_production_job_items_sequence"),
        Index("ix_product_production_job_items_job", "job_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("product_production_jobs.id"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    output_json: Mapped[dict[str, object]] = mapped_column(JSON_DOCUMENT, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
