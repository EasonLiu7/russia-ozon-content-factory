from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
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
from app.modules.catalog.types import (
    AssetKind,
    CandidateStatus,
    CaptureOutcome,
    CorrectionDecisionType,
    MappingSource,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)


_JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")


def _enum_type(enum_class: type[StrEnum]) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=False,
        values_callable=lambda values: [item.value for item in values],
    )


def _account_foreign_key(table_name: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["account_id"],
        ["accounts.id"],
        name=f"fk_{table_name}_account",
        ondelete="RESTRICT",
    )


class SourceProduct(Base):
    __tablename__ = "source_products"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "account_id", "source_platform", "supplier_product_id",
            name="uq_source_products_account_platform_supplier",
        ),
        UniqueConstraint("account_id", "id", name="uq_source_products_account_id"),
        CheckConstraint("source_platform = '1688'", name="ck_source_products_platform"),
        CheckConstraint("row_version >= 1", name="ck_source_products_row_version"),
        _account_foreign_key("source_products"),
        Index("ix_source_products_account_created_at", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_platform: Mapped[str] = mapped_column(String(4), nullable=False, default="1688")
    supplier_product_id: Mapped[str] = mapped_column(String(128), nullable=False)
    canonical_product_url: Mapped[str] = mapped_column(Text, nullable=False)
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CaptureSnapshot(Base):
    __tablename__ = "capture_snapshots"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "source_product_id", "semantic_digest",
            name="uq_capture_snapshots_source_digest",
        ),
        UniqueConstraint("account_id", "id", name="uq_capture_snapshots_account_id"),
        UniqueConstraint(
            "account_id", "source_product_id", "id",
            name="uq_capture_snapshots_account_source_id",
        ),
        CheckConstraint("schema_version = '1.1'", name="ck_capture_snapshots_schema_version"),
        CheckConstraint(
            "status IN ('DRAFT', 'CONFIRMED')", name="ck_capture_snapshots_status"
        ),
        CheckConstraint(
            "(status = 'DRAFT' AND confirmed_at IS NULL) OR "
            "(status = 'CONFIRMED' AND confirmed_at IS NOT NULL)",
            name="ck_capture_snapshots_confirmation",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_capture_snapshots_account_source_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["id"], ["upload_batches.snapshot_id"],
            name="fk_capture_snapshots_upload_snapshot_id", ondelete="RESTRICT",
        ),
        Index("ix_capture_snapshots_source_created_at", "source_product_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(8), nullable=False, default="1.1")
    semantic_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    status: Mapped[SnapshotStatus] = mapped_column(
        _enum_type(SnapshotStatus), nullable=False, default=SnapshotStatus.DRAFT
    )
    first_captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CaptureAttempt(Base):
    __tablename__ = "capture_attempts"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint("upload_batch_id", name="uq_capture_attempts_upload_batch_id"),
        CheckConstraint(
            "outcome IN ('PENDING', 'CREATED_SNAPSHOT', 'REUSED_SNAPSHOT', 'FAILED')",
            name="ck_capture_attempts_outcome",
        ),
        CheckConstraint(
            "(outcome = 'PENDING' AND snapshot_id IS NULL AND failure_code IS NULL "
            "AND completed_at IS NULL) OR "
            "(outcome IN ('CREATED_SNAPSHOT', 'REUSED_SNAPSHOT') "
            "AND snapshot_id IS NOT NULL AND failure_code IS NULL AND completed_at IS NOT NULL) OR "
            "(outcome = 'FAILED' AND snapshot_id IS NULL AND failure_code IS NOT NULL "
            "AND completed_at IS NOT NULL)",
            name="ck_capture_attempts_state",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_capture_attempts_account_source_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_capture_attempts_account_source_snapshot",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["upload_batch_id"], ["upload_batches.id"],
            name="fk_capture_attempts_upload_batch", ondelete="RESTRICT",
        ),
        Index("ix_capture_attempts_source_captured_at", "source_product_id", "captured_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    upload_batch_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    collector_version: Mapped[str] = mapped_column(String(100), nullable=False)
    submitted_manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[CaptureOutcome] = mapped_column(
        _enum_type(CaptureOutcome), nullable=False, default=CaptureOutcome.PENDING
    )
    snapshot_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Asset(Base):
    __tablename__ = "assets"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint("upload_item_id", name="uq_assets_upload_item_id"),
        UniqueConstraint("snapshot_id", "client_id", name="uq_assets_snapshot_client_id"),
        UniqueConstraint(
            "account_id", "snapshot_id", "id", name="uq_assets_account_snapshot_id"
        ),
        CheckConstraint(
            "kind IN ('product_image', 'detail_image', 'instruction_image', "
            "'sku_image', 'package_image')",
            name="ck_assets_kind",
        ),
        CheckConstraint("byte_size > 0", name="ck_assets_byte_size"),
        CheckConstraint(
            "(width_px IS NULL AND height_px IS NULL) OR "
            "(width_px IS NOT NULL AND height_px IS NOT NULL "
            "AND width_px > 0 AND height_px > 0)",
            name="ck_assets_dimensions",
        ),
        CheckConstraint(
            "content_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_assets_content_type",
        ),
        CheckConstraint(
            "sha256_hex ~ '^[0-9a-f]{64}$'", name="ck_assets_sha256_hex"
        ).ddl_if(dialect="postgresql"),
        ForeignKeyConstraint(
            ["account_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.id"],
            name="fk_assets_account_snapshot",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["upload_item_id"], ["upload_items.id"],
            name="fk_assets_upload_item", ondelete="RESTRICT",
        ),
        Index("ix_assets_snapshot_kind", "snapshot_id", "kind"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    upload_item_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    client_id: Mapped[str] = mapped_column(String(128), nullable=False)
    kind: Mapped[AssetKind] = mapped_column(_enum_type(AssetKind), nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    content_type: Mapped[str] = mapped_column(String(32), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_url_canonical: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Sku(Base):
    __tablename__ = "skus"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "source_product_id", "identity_kind", "identity_value",
            name="uq_skus_source_identity",
        ),
        UniqueConstraint(
            "account_id", "source_product_id", "id", name="uq_skus_account_source_id"
        ),
        CheckConstraint(
            "identity_kind IN ('SUPPLIER_ID', 'ATTRIBUTE_DIGEST', 'MANUAL_CANONICAL')",
            name="ck_skus_identity_kind",
        ),
        CheckConstraint(
            "lifecycle_status IN ('ACTIVE', 'REVIEW_REQUIRED', 'MISSING_LATEST', "
            "'RETIRED_CONFIRMED')",
            name="ck_skus_lifecycle_status",
        ),
        CheckConstraint("row_version >= 1", name="ck_skus_row_version"),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_skus_account_source_product", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "last_seen_snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_skus_account_source_last_snapshot", ondelete="RESTRICT",
        ),
        Index(
            "ux_skus_account_source_supplier",
            "account_id", "source_product_id", "supplier_sku_id",
            unique=True,
            postgresql_where=text("supplier_sku_id IS NOT NULL"),
        ),
        Index("ix_skus_account_lifecycle", "account_id", "lifecycle_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    supplier_sku_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    identity_kind: Mapped[SkuIdentityKind] = mapped_column(
        _enum_type(SkuIdentityKind), nullable=False
    )
    identity_value: Mapped[str] = mapped_column(String(128), nullable=False)
    identity_needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    lifecycle_status: Mapped[SkuLifecycleStatus] = mapped_column(
        _enum_type(SkuLifecycleStatus), nullable=False, default=SkuLifecycleStatus.ACTIVE
    )
    last_seen_snapshot_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SnapshotSku(Base):
    __tablename__ = "snapshot_skus"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint("snapshot_id", "sku_id", name="uq_snapshot_skus_snapshot_sku"),
        UniqueConstraint(
            "account_id", "snapshot_id", "id", name="uq_snapshot_skus_account_snapshot_id"
        ),
        CheckConstraint(
            "attributes_digest ~ '^[0-9a-f]{64}$'",
            name="ck_snapshot_skus_attributes_digest",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint("price_cny IS NULL OR price_cny >= 0", name="ck_snapshot_skus_price"),
        CheckConstraint(
            "minimum_order_quantity IS NULL OR minimum_order_quantity > 0",
            name="ck_snapshot_skus_minimum_order_quantity",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_snapshot_skus_account_source_snapshot", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_snapshot_skus_account_source_sku", ondelete="RESTRICT",
        ),
        Index("ix_snapshot_skus_snapshot_position", "snapshot_id", "source_position"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sku_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    supplier_sku_id_observed: Mapped[str | None] = mapped_column(String(200), nullable=True)
    supplier_sku_name_zh: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    attributes_json: Mapped[list[dict[str, object]]] = mapped_column(
        _JSON_DOCUMENT, nullable=False
    )
    attributes_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    price_cny: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    minimum_order_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 3), nullable=True
    )
    source_position: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment=(
            "v1.1 reserved source metadata; not accepted from manifests and not identity/order"
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SnapshotSkuAsset(Base):
    __tablename__ = "snapshot_sku_assets"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        CheckConstraint(
            "mapping_source IN ('MANIFEST_EXPLICIT', 'INFERRED_CANDIDATE')",
            name="ck_snapshot_sku_assets_mapping_source",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_snapshot_sku_assets_confidence",
        ),
        CheckConstraint(
            "mapping_source <> 'INFERRED_CANDIDATE' OR is_effective_by_source = false",
            name="ck_snapshot_sku_assets_effective_source",
        ),
        ForeignKeyConstraint(
            ["account_id", "snapshot_id", "snapshot_sku_id"],
            ["snapshot_skus.account_id", "snapshot_skus.snapshot_id", "snapshot_skus.id"],
            name="fk_snapshot_sku_assets_account_snapshot_snapshot_sku",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "snapshot_id", "asset_id"],
            ["assets.account_id", "assets.snapshot_id", "assets.id"],
            name="fk_snapshot_sku_assets_account_snapshot_asset",
            ondelete="RESTRICT",
        ),
        Index("ix_snapshot_sku_assets_asset", "asset_id"),
    )

    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_sku_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    asset_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    mapping_source: Mapped[MappingSource] = mapped_column(
        _enum_type(MappingSource), nullable=False
    )
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    evidence_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    is_effective_by_source: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SkuIdentityCandidate(Base):
    __tablename__ = "sku_identity_candidates"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "source_product_id", "snapshot_id", "candidate_sku_id", "existing_sku_id",
            name="uq_sku_identity_candidates_pair",
        ),
        CheckConstraint(
            "candidate_sku_id <> existing_sku_id",
            name="ck_sku_identity_candidates_distinct",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_sku_identity_candidates_confidence",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED_SAME', 'CONFIRMED_DIFFERENT')",
            name="ck_sku_identity_candidates_status",
        ),
        CheckConstraint(
            "(status = 'PENDING' AND decided_by_account_id IS NULL AND decided_at IS NULL) OR "
            "(status IN ('CONFIRMED_SAME', 'CONFIRMED_DIFFERENT') "
            "AND decided_by_account_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_sku_identity_candidates_decision",
        ),
        CheckConstraint(
            "decided_by_account_id IS NULL OR decided_by_account_id = account_id",
            name="ck_sku_identity_candidates_decider_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_sku_identity_candidates_account_source_snapshot",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "candidate_sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_sku_identity_candidates_candidate_sku", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "existing_sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_sku_identity_candidates_existing_sku", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["decided_by_account_id"], ["accounts.id"],
            name="fk_sku_identity_candidates_decided_by_account", ondelete="RESTRICT",
        ),
        Index("ix_sku_identity_candidates_account_status", "account_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    candidate_sku_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    existing_sku_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    evidence_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    status: Mapped[CandidateStatus] = mapped_column(
        _enum_type(CandidateStatus), nullable=False, default=CandidateStatus.PENDING
    )
    decided_by_account_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CatalogCorrection(Base):
    __tablename__ = "catalog_corrections"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id"), nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    __table_args__ = (
        UniqueConstraint(
            "account_id", "source_product_id", "snapshot_id", "id",
            name="uq_catalog_corrections_account_scope_id",
        ),
        UniqueConstraint(
            "event_order", name="uq_catalog_corrections_event_order"
        ),
        UniqueConstraint(
            "account_id", "source_product_id", "snapshot_id", "supersedes_id",
            name="uq_catalog_corrections_scope_supersedes",
        ),
        CheckConstraint(
            "decision_type IN ('ASSET_INCLUDE', 'ASSET_EXCLUDE', 'ASSET_RECLASSIFY', "
            "'SKU_MAPPING_CONFIRM', 'SKU_MAPPING_REJECT', 'SKU_STATUS_CHANGE', "
            "'CORRECTION_REVOKE')",
            name="ck_catalog_corrections_decision_type",
        ),
        CheckConstraint(
            "sku_id IS NULL OR related_sku_id IS NULL OR sku_id <> related_sku_id",
            name="ck_catalog_corrections_distinct_skus",
        ),
        CheckConstraint("id <> supersedes_id", name="ck_catalog_corrections_not_self_superseding"),
        CheckConstraint(
            "(decision_type IN ('ASSET_INCLUDE', 'ASSET_EXCLUDE') "
            "AND asset_id IS NOT NULL AND related_sku_id IS NULL AND supersedes_id IS NULL) OR "
            "(decision_type = 'ASSET_RECLASSIFY' AND asset_id IS NOT NULL AND sku_id IS NULL "
            "AND related_sku_id IS NULL AND supersedes_id IS NULL) OR "
            "(decision_type IN ('SKU_MAPPING_CONFIRM', 'SKU_MAPPING_REJECT') "
            "AND sku_id IS NOT NULL AND related_sku_id IS NOT NULL AND asset_id IS NULL "
            "AND supersedes_id IS NULL AND sku_id <> related_sku_id) OR "
            "(decision_type = 'SKU_STATUS_CHANGE' AND sku_id IS NOT NULL AND asset_id IS NULL "
            "AND related_sku_id IS NULL AND supersedes_id IS NULL) OR "
            "(decision_type = 'CORRECTION_REVOKE' AND supersedes_id IS NOT NULL "
            "AND sku_id IS NULL AND asset_id IS NULL AND related_sku_id IS NULL)",
            name="ck_catalog_corrections_target",
        ),
        CheckConstraint("length(trim(reason)) > 0", name="ck_catalog_corrections_reason"),
        CheckConstraint(
            "actor_account_id = account_id",
            name="ck_catalog_corrections_actor_account",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_catalog_corrections_account_source_product", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_catalog_corrections_account_source_snapshot", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_catalog_corrections_sku", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "snapshot_id", "asset_id"],
            ["assets.account_id", "assets.snapshot_id", "assets.id"],
            name="fk_catalog_corrections_asset", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "related_sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_catalog_corrections_related_sku", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id", "supersedes_id"],
            [
                "catalog_corrections.account_id",
                "catalog_corrections.source_product_id",
                "catalog_corrections.snapshot_id",
                "catalog_corrections.id",
            ],
            name="fk_catalog_corrections_supersedes", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_account_id"], ["accounts.id"],
            name="fk_catalog_corrections_actor_account", ondelete="RESTRICT",
        ),
        Index("ix_catalog_corrections_snapshot_created_at", "snapshot_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_product_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    decision_type: Mapped[CorrectionDecisionType] = mapped_column(
        _enum_type(CorrectionDecisionType), nullable=False
    )
    sku_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    asset_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    related_sku_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    payload_json: Mapped[dict[str, object]] = mapped_column(_JSON_DOCUMENT, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    supersedes_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    actor_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    before_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    after_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    event_order: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=FetchedValue()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
