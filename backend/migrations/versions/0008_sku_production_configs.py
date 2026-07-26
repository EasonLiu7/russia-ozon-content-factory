"""Add SKU production configuration and idempotency command persistence.

Revision ID: 0008_sku_production_configs
Revises: 0007_import_outbox_retry
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0008_sku_production_configs"
down_revision = "0007_import_outbox_retry"
branch_labels = None
depends_on = None


DIMENSION_EVIDENCE_DIGEST_CHECK = (
    "dimension_evidence_digest IS NULL OR "
    "(length(dimension_evidence_digest) = 64 AND "
    "lower(dimension_evidence_digest) = dimension_evidence_digest AND "
    "replace(replace(replace(replace(replace(replace(replace(replace("
    "replace(replace(replace(replace(replace(replace(replace(replace("
    "dimension_evidence_digest, '0', ''), '1', ''), '2', ''), '3', ''), "
    "'4', ''), '5', ''), '6', ''), '7', ''), '8', ''), '9', ''), "
    "'a', ''), 'b', ''), 'c', ''), 'd', ''), 'e', ''), 'f', '') = '')"
)


def upgrade() -> None:
    response_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "sku_production_configs",
        sa.Column("sku_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("selection_status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("main_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scene_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("benefit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dimension_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("package_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("comparison_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("insufficient_reason", sa.String(length=500), nullable=True),
        sa.Column("dimension_evidence_snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("dimension_evidence_digest", sa.String(length=64), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("selection_status IN ('PENDING', 'SELECTED', 'NOT_SELECTED', 'INSUFFICIENT_DATA')", name="ck_sku_production_configs_selection_status"),
        sa.CheckConstraint("main_count BETWEEN 0 AND 10", name="ck_sku_production_configs_main_count"),
        sa.CheckConstraint("scene_count BETWEEN 0 AND 10", name="ck_sku_production_configs_scene_count"),
        sa.CheckConstraint("benefit_count BETWEEN 0 AND 10", name="ck_sku_production_configs_benefit_count"),
        sa.CheckConstraint("dimension_count BETWEEN 0 AND 10", name="ck_sku_production_configs_dimension_count"),
        sa.CheckConstraint("usage_count BETWEEN 0 AND 10", name="ck_sku_production_configs_usage_count"),
        sa.CheckConstraint("package_count BETWEEN 0 AND 10", name="ck_sku_production_configs_package_count"),
        sa.CheckConstraint("comparison_count BETWEEN 0 AND 10", name="ck_sku_production_configs_comparison_count"),
        sa.CheckConstraint("(selection_status = 'SELECTED' AND main_count + scene_count + benefit_count + dimension_count + usage_count + package_count + comparison_count BETWEEN 1 AND 30) OR (selection_status <> 'SELECTED' AND main_count + scene_count + benefit_count + dimension_count + usage_count + package_count + comparison_count = 0)", name="ck_sku_production_configs_selection_quantities"),
        sa.CheckConstraint("(selection_status = 'INSUFFICIENT_DATA' AND insufficient_reason IS NOT NULL AND length(trim(insufficient_reason)) BETWEEN 1 AND 500) OR (selection_status <> 'INSUFFICIENT_DATA' AND insufficient_reason IS NULL)", name="ck_sku_production_configs_insufficient_reason"),
        sa.CheckConstraint("(dimension_count = 0 AND dimension_evidence_snapshot_id IS NULL AND dimension_evidence_digest IS NULL) OR (dimension_count > 0 AND dimension_evidence_snapshot_id IS NOT NULL AND dimension_evidence_digest IS NOT NULL)", name="ck_sku_production_configs_dimension_evidence"),
        sa.CheckConstraint(DIMENSION_EVIDENCE_DIGEST_CHECK, name="ck_sku_production_configs_dimension_evidence_digest"),
        sa.CheckConstraint("row_version >= 1", name="ck_sku_production_configs_row_version"),
        sa.ForeignKeyConstraint(["account_id", "source_product_id", "sku_id"], ["skus.account_id", "skus.source_product_id", "skus.id"], name="fk_sku_production_configs_account_source_sku", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["account_id", "source_product_id", "dimension_evidence_snapshot_id"], ["capture_snapshots.account_id", "capture_snapshots.source_product_id", "capture_snapshots.id"], name="fk_sku_production_configs_account_source_dimension_snapshot", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("sku_id"),
    )
    op.create_index("ix_sku_production_configs_account_source", "sku_production_configs", ["account_id", "source_product_id"])
    op.create_table(
        "production_config_commands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("response_json", response_json, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_production_config_commands_account", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_production_config_commands_account_key"),
    )
    op.create_index("ix_production_config_commands_account_created_at", "production_config_commands", ["account_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_production_config_commands_account_created_at", table_name="production_config_commands")
    op.drop_table("production_config_commands")
    op.drop_index("ix_sku_production_configs_account_source", table_name="sku_production_configs")
    op.drop_table("sku_production_configs")
