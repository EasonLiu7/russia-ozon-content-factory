"""建立商品快照与 SKU 目录模型。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0004_catalog_snapshot_sku"
down_revision: str | None = "0003_upload_cleanup_claim_lease"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_platform", sa.String(length=4), nullable=False),
        sa.Column("supplier_product_id", sa.String(length=128), nullable=False),
        sa.Column("canonical_product_url", sa.Text(), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("source_platform = '1688'", name="ck_source_products_platform"),
        sa.CheckConstraint("row_version >= 1", name="ck_source_products_row_version"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_source_products_account",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_products"),
        sa.UniqueConstraint(
            "account_id", "source_platform", "supplier_product_id",
            name="uq_source_products_account_platform_supplier",
        ),
        sa.UniqueConstraint("account_id", "id", name="uq_source_products_account_id"),
    )
    op.create_index(
        "ix_source_products_account_created_at", "source_products",
        ["account_id", "created_at"], unique=False,
    )

    op.create_table(
        "capture_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("schema_version", sa.String(length=8), nullable=False),
        sa.Column("semantic_digest", sa.String(length=64), nullable=False),
        sa.Column("manifest_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=9), nullable=False),
        sa.Column("first_captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("schema_version = '1.1'", name="ck_capture_snapshots_schema_version"),
        sa.CheckConstraint("status IN ('DRAFT', 'CONFIRMED')", name="ck_capture_snapshots_status"),
        sa.CheckConstraint(
            "(status = 'DRAFT' AND confirmed_at IS NULL) OR "
            "(status = 'CONFIRMED' AND confirmed_at IS NOT NULL)",
            name="ck_capture_snapshots_confirmation",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_capture_snapshots_account_source_product", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["id"], ["upload_batches.snapshot_id"],
            name="fk_capture_snapshots_upload_snapshot_id", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_capture_snapshots"),
        sa.UniqueConstraint(
            "source_product_id", "semantic_digest", name="uq_capture_snapshots_source_digest"
        ),
        sa.UniqueConstraint("account_id", "id", name="uq_capture_snapshots_account_id"),
        sa.UniqueConstraint(
            "account_id", "source_product_id", "id",
            name="uq_capture_snapshots_account_source_id",
        ),
    )
    op.create_index(
        "ix_capture_snapshots_source_created_at", "capture_snapshots",
        ["source_product_id", "created_at"], unique=False,
    )

    op.create_table(
        "capture_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("upload_batch_id", sa.Uuid(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("collector_version", sa.String(length=100), nullable=False),
        sa.Column("submitted_manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("failure_code", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('PENDING', 'CREATED_SNAPSHOT', 'REUSED_SNAPSHOT', 'FAILED')",
            name="ck_capture_attempts_outcome",
        ),
        sa.CheckConstraint(
            "(outcome = 'PENDING' AND snapshot_id IS NULL AND failure_code IS NULL "
            "AND completed_at IS NULL) OR "
            "(outcome IN ('CREATED_SNAPSHOT', 'REUSED_SNAPSHOT') "
            "AND snapshot_id IS NOT NULL AND failure_code IS NULL AND completed_at IS NOT NULL) OR "
            "(outcome = 'FAILED' AND snapshot_id IS NULL AND failure_code IS NOT NULL "
            "AND completed_at IS NOT NULL)",
            name="ck_capture_attempts_state",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_capture_attempts_account_source_product", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.source_product_id", "capture_snapshots.id"],
            name="fk_capture_attempts_account_source_snapshot", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["upload_batch_id"], ["upload_batches.id"],
            name="fk_capture_attempts_upload_batch", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_capture_attempts"),
        sa.UniqueConstraint("upload_batch_id", name="uq_capture_attempts_upload_batch_id"),
    )
    op.create_index(
        "ix_capture_attempts_source_captured_at", "capture_attempts",
        ["source_product_id", "captured_at"], unique=False,
    )

    op.create_table(
        "assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("upload_item_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("kind", sa.String(length=17), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=32), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=True),
        sa.Column("height_px", sa.Integer(), nullable=True),
        sa.Column("source_url_canonical", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('product_image', 'detail_image', 'instruction_image', "
            "'sku_image', 'package_image')", name="ck_assets_kind",
        ),
        sa.CheckConstraint("byte_size > 0", name="ck_assets_byte_size"),
        sa.CheckConstraint(
            "(width_px IS NULL AND height_px IS NULL) OR "
            "(width_px IS NOT NULL AND height_px IS NOT NULL "
            "AND width_px > 0 AND height_px > 0)",
            name="ck_assets_dimensions",
        ),
        sa.CheckConstraint(
            "content_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_assets_content_type",
        ),
        sa.CheckConstraint("sha256_hex ~ '^[0-9a-f]{64}$'", name="ck_assets_sha256_hex"),
        sa.ForeignKeyConstraint(
            ["account_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.id"],
            name="fk_assets_account_snapshot", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["upload_item_id"], ["upload_items.id"],
            name="fk_assets_upload_item", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_assets"),
        sa.UniqueConstraint("upload_item_id", name="uq_assets_upload_item_id"),
        sa.UniqueConstraint("snapshot_id", "client_id", name="uq_assets_snapshot_client_id"),
        sa.UniqueConstraint(
            "account_id", "snapshot_id", "id", name="uq_assets_account_snapshot_id"
        ),
    )
    op.create_index("ix_assets_snapshot_kind", "assets", ["snapshot_id", "kind"], unique=False)

    op.create_table(
        "skus",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_sku_id", sa.String(length=200), nullable=True),
        sa.Column("identity_kind", sa.String(length=16), nullable=False),
        sa.Column("identity_value", sa.String(length=128), nullable=False),
        sa.Column("identity_needs_review", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("lifecycle_status", sa.String(length=17), nullable=False),
        sa.Column("last_seen_snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "identity_kind IN ('SUPPLIER_ID', 'ATTRIBUTE_DIGEST', 'MANUAL_CANONICAL')",
            name="ck_skus_identity_kind",
        ),
        sa.CheckConstraint(
            "lifecycle_status IN ('ACTIVE', 'REVIEW_REQUIRED', 'MISSING_LATEST', "
            "'RETIRED_CONFIRMED')", name="ck_skus_lifecycle_status",
        ),
        sa.CheckConstraint("row_version >= 1", name="ck_skus_row_version"),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_skus_account_source_product", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "last_seen_snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.source_product_id", "capture_snapshots.id"],
            name="fk_skus_account_source_last_snapshot", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_skus"),
        sa.UniqueConstraint(
            "source_product_id", "identity_kind", "identity_value", name="uq_skus_source_identity"
        ),
        sa.UniqueConstraint(
            "account_id", "source_product_id", "id", name="uq_skus_account_source_id"
        ),
    )
    op.create_index(
        "ux_skus_account_source_supplier", "skus",
        ["account_id", "source_product_id", "supplier_sku_id"], unique=True,
        postgresql_where=sa.text("supplier_sku_id IS NOT NULL"),
    )
    op.create_index(
        "ix_skus_account_lifecycle", "skus", ["account_id", "lifecycle_status"], unique=False
    )

    op.create_table(
        "snapshot_skus",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("sku_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_sku_id_observed", sa.String(length=200), nullable=True),
        sa.Column("supplier_sku_name_zh", sa.String(length=1000), nullable=True),
        sa.Column("attributes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("attributes_digest", sa.String(length=64), nullable=False),
        sa.Column("price_cny", sa.Numeric(18, 2), nullable=True),
        sa.Column("minimum_order_quantity", sa.Numeric(18, 3), nullable=True),
        sa.Column("source_position", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "attributes_digest ~ '^[0-9a-f]{64}$'", name="ck_snapshot_skus_attributes_digest"
        ),
        sa.CheckConstraint("price_cny IS NULL OR price_cny >= 0", name="ck_snapshot_skus_price"),
        sa.CheckConstraint(
            "minimum_order_quantity IS NULL OR minimum_order_quantity > 0",
            name="ck_snapshot_skus_minimum_order_quantity",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.source_product_id", "capture_snapshots.id"],
            name="fk_snapshot_skus_account_source_snapshot", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_snapshot_skus_account_source_sku", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_snapshot_skus"),
        sa.UniqueConstraint("snapshot_id", "sku_id", name="uq_snapshot_skus_snapshot_sku"),
        sa.UniqueConstraint(
            "account_id", "snapshot_id", "id", name="uq_snapshot_skus_account_snapshot_id"
        ),
    )
    op.create_index(
        "ix_snapshot_skus_snapshot_position", "snapshot_skus",
        ["snapshot_id", "source_position"], unique=False,
    )

    op.create_table(
        "snapshot_sku_assets",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_sku_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("mapping_source", sa.String(length=18), nullable=False),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("evidence_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_effective_by_source", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "mapping_source IN ('MANIFEST_EXPLICIT', 'INFERRED_CANDIDATE')",
            name="ck_snapshot_sku_assets_mapping_source",
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_snapshot_sku_assets_confidence"
        ),
        sa.CheckConstraint(
            "mapping_source <> 'INFERRED_CANDIDATE' OR is_effective_by_source = false",
            name="ck_snapshot_sku_assets_effective_source",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "snapshot_id", "snapshot_sku_id"],
            ["snapshot_skus.account_id", "snapshot_skus.snapshot_id", "snapshot_skus.id"],
            name="fk_snapshot_sku_assets_account_snapshot_snapshot_sku", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "snapshot_id", "asset_id"],
            ["assets.account_id", "assets.snapshot_id", "assets.id"],
            name="fk_snapshot_sku_assets_account_snapshot_asset", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("snapshot_sku_id", "asset_id", name="pk_snapshot_sku_assets"),
    )
    op.create_index(
        "ix_snapshot_sku_assets_asset", "snapshot_sku_assets", ["asset_id"], unique=False
    )

    op.create_table(
        "sku_identity_candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_sku_id", sa.Uuid(), nullable=False),
        sa.Column("existing_sku_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("evidence_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=19), nullable=False),
        sa.Column("decided_by_account_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "candidate_sku_id <> existing_sku_id", name="ck_sku_identity_candidates_distinct"
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name="ck_sku_identity_candidates_confidence"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED_SAME', 'CONFIRMED_DIFFERENT')",
            name="ck_sku_identity_candidates_status",
        ),
        sa.CheckConstraint(
            "(status = 'PENDING' AND decided_by_account_id IS NULL AND decided_at IS NULL) OR "
            "(status IN ('CONFIRMED_SAME', 'CONFIRMED_DIFFERENT') "
            "AND decided_by_account_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_sku_identity_candidates_decision",
        ),
        sa.CheckConstraint(
            "decided_by_account_id IS NULL OR decided_by_account_id = account_id",
            name="ck_sku_identity_candidates_decider_account",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.source_product_id", "capture_snapshots.id"],
            name="fk_sku_identity_candidates_account_source_snapshot", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "candidate_sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_sku_identity_candidates_candidate_sku", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "existing_sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_sku_identity_candidates_existing_sku", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_account_id"], ["accounts.id"],
            name="fk_sku_identity_candidates_decided_by_account", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sku_identity_candidates"),
        sa.UniqueConstraint(
            "source_product_id", "snapshot_id", "candidate_sku_id", "existing_sku_id",
            name="uq_sku_identity_candidates_pair",
        ),
    )
    op.create_index(
        "ix_sku_identity_candidates_account_status", "sku_identity_candidates",
        ["account_id", "status"], unique=False,
    )

    op.create_table(
        "catalog_corrections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("decision_type", sa.String(length=19), nullable=False),
        sa.Column("sku_id", sa.Uuid(), nullable=True),
        sa.Column("asset_id", sa.Uuid(), nullable=True),
        sa.Column("related_sku_id", sa.Uuid(), nullable=True),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("actor_account_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("before_digest", sa.String(length=64), nullable=False),
        sa.Column("after_digest", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "decision_type IN ('ASSET_INCLUDE', 'ASSET_EXCLUDE', 'ASSET_RECLASSIFY', "
            "'SKU_MAPPING_CONFIRM', 'SKU_MAPPING_REJECT', 'SKU_STATUS_CHANGE', "
            "'CORRECTION_REVOKE')", name="ck_catalog_corrections_decision_type",
        ),
        sa.CheckConstraint(
            "sku_id IS NULL OR related_sku_id IS NULL OR sku_id <> related_sku_id",
            name="ck_catalog_corrections_distinct_skus",
        ),
        sa.CheckConstraint("id <> supersedes_id", name="ck_catalog_corrections_not_self_superseding"),
        sa.CheckConstraint(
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
        sa.CheckConstraint("length(trim(reason)) > 0", name="ck_catalog_corrections_reason"),
        sa.CheckConstraint(
            "actor_account_id = account_id", name="ck_catalog_corrections_actor_account"
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_catalog_corrections_account_source_product", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            ["capture_snapshots.account_id", "capture_snapshots.source_product_id", "capture_snapshots.id"],
            name="fk_catalog_corrections_account_source_snapshot", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_catalog_corrections_sku", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "snapshot_id", "asset_id"],
            ["assets.account_id", "assets.snapshot_id", "assets.id"],
            name="fk_catalog_corrections_asset", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "related_sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_catalog_corrections_related_sku", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id", "supersedes_id"],
            [
                "catalog_corrections.account_id", "catalog_corrections.source_product_id",
                "catalog_corrections.snapshot_id", "catalog_corrections.id",
            ],
            name="fk_catalog_corrections_supersedes", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_account_id"], ["accounts.id"],
            name="fk_catalog_corrections_actor_account", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_catalog_corrections"),
        sa.UniqueConstraint(
            "account_id", "source_product_id", "snapshot_id", "id",
            name="uq_catalog_corrections_account_scope_id",
        ),
    )
    op.create_index(
        "ix_catalog_corrections_snapshot_created_at", "catalog_corrections",
        ["snapshot_id", "created_at"], unique=False,
    )

    op.execute(
        """
        CREATE FUNCTION catalog_guard_snapshot_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'DRAFT'
                   AND NEW.status = 'CONFIRMED'
                   AND OLD.confirmed_at IS NULL
                   AND NEW.confirmed_at IS NOT NULL
                   AND NEW.id IS NOT DISTINCT FROM OLD.id
                   AND NEW.account_id IS NOT DISTINCT FROM OLD.account_id
                   AND NEW.source_product_id IS NOT DISTINCT FROM OLD.source_product_id
                   AND NEW.schema_version IS NOT DISTINCT FROM OLD.schema_version
                   AND NEW.semantic_digest IS NOT DISTINCT FROM OLD.semantic_digest
                   AND NEW.manifest_json IS NOT DISTINCT FROM OLD.manifest_json
                   AND NEW.first_captured_at IS NOT DISTINCT FROM OLD.first_captured_at
                   AND NEW.created_at IS NOT DISTINCT FROM OLD.created_at
                THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION USING MESSAGE = 'CATALOG_SNAPSHOT_IMMUTABLE';
            END IF;

            IF OLD.status = 'DRAFT' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION USING MESSAGE = 'CATALOG_SNAPSHOT_IMMUTABLE';
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION catalog_guard_snapshot_child_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            parent_status text;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT status
                  INTO parent_status
                  FROM capture_snapshots
                 WHERE id = NEW.snapshot_id;

                IF NOT FOUND OR parent_status IS DISTINCT FROM 'DRAFT' THEN
                    RAISE EXCEPTION USING MESSAGE = 'CATALOG_SNAPSHOT_IMMUTABLE';
                END IF;
                RETURN NEW;
            END IF;

            IF TG_OP = 'UPDATE' THEN
                SELECT status
                  INTO parent_status
                  FROM capture_snapshots
                 WHERE id = NEW.snapshot_id;

                IF NEW.snapshot_id IS DISTINCT FROM OLD.snapshot_id
                   OR NOT FOUND
                   OR parent_status IS DISTINCT FROM 'DRAFT'
                THEN
                    RAISE EXCEPTION USING MESSAGE = 'CATALOG_SNAPSHOT_IMMUTABLE';
                END IF;
                RETURN NEW;
            END IF;

            SELECT status
              INTO parent_status
              FROM capture_snapshots
             WHERE id = OLD.snapshot_id;

            IF NOT FOUND OR parent_status IS DISTINCT FROM 'DRAFT' THEN
                RAISE EXCEPTION USING MESSAGE = 'CATALOG_SNAPSHOT_IMMUTABLE';
            END IF;

            RETURN OLD;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION catalog_guard_correction_append_only()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION USING MESSAGE = 'CATALOG_CORRECTION_APPEND_ONLY';
        END;
        $$
        """
    )
    op.execute(
        """CREATE TRIGGER trg_capture_snapshots_immutable
        BEFORE UPDATE OR DELETE ON capture_snapshots
        FOR EACH ROW EXECUTE FUNCTION catalog_guard_snapshot_mutation()"""
    )
    op.execute(
        """CREATE TRIGGER trg_assets_snapshot_immutable
        BEFORE INSERT OR UPDATE OR DELETE ON assets
        FOR EACH ROW EXECUTE FUNCTION catalog_guard_snapshot_child_mutation()"""
    )
    op.execute(
        """CREATE TRIGGER trg_snapshot_skus_snapshot_immutable
        BEFORE INSERT OR UPDATE OR DELETE ON snapshot_skus
        FOR EACH ROW EXECUTE FUNCTION catalog_guard_snapshot_child_mutation()"""
    )
    op.execute(
        """CREATE TRIGGER trg_snapshot_sku_assets_snapshot_immutable
        BEFORE INSERT OR UPDATE OR DELETE ON snapshot_sku_assets
        FOR EACH ROW EXECUTE FUNCTION catalog_guard_snapshot_child_mutation()"""
    )
    op.execute(
        """CREATE TRIGGER trg_catalog_corrections_append_only
        BEFORE UPDATE OR DELETE ON catalog_corrections
        FOR EACH ROW EXECUTE FUNCTION catalog_guard_correction_append_only()"""
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER trg_catalog_corrections_append_only ON catalog_corrections"
    )
    op.execute(
        "DROP TRIGGER trg_snapshot_sku_assets_snapshot_immutable ON snapshot_sku_assets"
    )
    op.execute("DROP TRIGGER trg_snapshot_skus_snapshot_immutable ON snapshot_skus")
    op.execute("DROP TRIGGER trg_assets_snapshot_immutable ON assets")
    op.execute("DROP TRIGGER trg_capture_snapshots_immutable ON capture_snapshots")
    op.execute("DROP FUNCTION catalog_guard_correction_append_only()")
    op.execute("DROP FUNCTION catalog_guard_snapshot_child_mutation()")
    op.execute("DROP FUNCTION catalog_guard_snapshot_mutation()")
    op.drop_table("catalog_corrections")
    op.drop_table("sku_identity_candidates")
    op.drop_table("snapshot_sku_assets")
    op.drop_table("snapshot_skus")
    op.drop_table("skus")
    op.drop_table("assets")
    op.drop_table("capture_attempts")
    op.drop_table("capture_snapshots")
    op.drop_table("source_products")
