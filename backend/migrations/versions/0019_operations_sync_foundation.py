"""建立多平台运营数据与同步治理公共底座。

Revision ID: 0019_operations_sync_foundation
Revises: 0018_ops_admin_access
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_operations_sync_foundation"
down_revision: str | None = "0018_ops_admin_access"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _scope_columns() -> list[sa.Column]:
    return [
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
    ]


def _scope_foreign_keys(table_name: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name=f"fk_{table_name}_business_space_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "organization_id", "business_space_id"],
            ["stores.id", "stores.organization_id", "stores.business_space_id"],
            name=f"fk_{table_name}_store_scope",
            ondelete="RESTRICT",
        ),
    ]


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_stores_id_org_space",
        "stores",
        ["id", "organization_id", "business_space_id"],
    )

    op.create_table(
        "store_platform_identities",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("market_code", sa.String(40), nullable=False),
        sa.Column("site_code", sa.String(40), nullable=False),
        sa.Column("external_seller_id", sa.String(160), nullable=True),
        sa.Column("external_store_id", sa.String(160), nullable=True),
        sa.Column("currency_code", sa.String(3), nullable=False),
        sa.Column("timezone_name", sa.String(64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *_scope_foreign_keys("store_platform_identities"),
        sa.CheckConstraint(
            "length(currency_code) = 3",
            name="ck_store_platform_identities_currency",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            "store_id",
            name="uq_store_platform_identities_id_scope",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "market_code",
            "site_code",
            name="uq_store_platform_identities_market",
        ),
    )
    op.create_index(
        "ix_store_platform_identities_scope",
        "store_platform_identities",
        ["organization_id", "business_space_id", "platform_code", "market_code"],
    )

    op.create_table(
        "platform_warehouses",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("external_warehouse_id", sa.String(160), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("warehouse_type", sa.String(80), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *_scope_foreign_keys("platform_warehouses"),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'UNKNOWN')",
            name="ck_platform_warehouses_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_warehouse_id",
            name="uq_platform_warehouses_external_id",
        ),
    )
    op.create_index(
        "ix_platform_warehouses_scope",
        "platform_warehouses",
        ["organization_id", "business_space_id", "store_id", "status"],
    )

    op.create_table(
        "platform_sync_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("resource_type", sa.String(80), nullable=False),
        sa.Column(
            "mode", sa.String(16), server_default="READ_ONLY", nullable=False
        ),
        sa.Column(
            "status", sa.String(16), server_default="PENDING", nullable=False
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("cursor_before_sha256", sa.String(64), nullable=True),
        sa.Column("cursor_after_sha256", sa.String(64), nullable=True),
        sa.Column("items_received", sa.Integer(), server_default="0", nullable=False),
        sa.Column("items_upserted", sa.Integer(), server_default="0", nullable=False),
        sa.Column("items_rejected", sa.Integer(), server_default="0", nullable=False),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "retryable", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column("safe_error_code", sa.String(80), nullable=True),
        sa.Column("error_detail_sha256", sa.String(64), nullable=True),
        sa.Column("requested_by_account_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *_scope_foreign_keys("platform_sync_runs"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'PARTIAL', 'CANCELLED')",
            name="ck_platform_sync_runs_status",
        ),
        sa.CheckConstraint(
            "mode IN ('READ_ONLY')", name="ck_platform_sync_runs_mode"
        ),
        sa.CheckConstraint(
            "items_received >= 0 AND items_upserted >= 0 "
            "AND items_rejected >= 0 AND retry_count >= 0",
            name="ck_platform_sync_runs_counts",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            "store_id",
            name="uq_platform_sync_runs_id_scope",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "idempotency_key",
            name="uq_platform_sync_runs_idempotency",
        ),
    )
    op.create_index(
        "ix_platform_sync_runs_scope_started",
        "platform_sync_runs",
        [
            "organization_id",
            "business_space_id",
            "store_id",
            "resource_type",
            "started_at",
        ],
    )

    op.create_table(
        "platform_sync_checkpoints",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("resource_type", sa.String(80), nullable=False),
        sa.Column("cursor_state_json", sa.JSON(), nullable=False),
        sa.Column("cursor_sha256", sa.String(64), nullable=False),
        sa.Column("watermark_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_successful_run_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *_scope_foreign_keys("platform_sync_checkpoints"),
        sa.ForeignKeyConstraint(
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "resource_type",
            name="uq_platform_sync_checkpoints_resource",
        ),
    )
    op.create_index(
        "ix_platform_sync_checkpoints_freshness",
        "platform_sync_checkpoints",
        ["organization_id", "business_space_id", "store_id", "updated_at"],
    )

    op.create_table(
        "platform_raw_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("sync_run_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("resource_type", sa.String(80), nullable=False),
        sa.Column("external_object_id", sa.String(200), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        *_scope_foreign_keys("platform_raw_snapshots"),
        sa.ForeignKeyConstraint(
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "sync_run_id",
            "resource_type",
            "external_object_id",
            "payload_sha256",
            name="uq_platform_raw_snapshots_idempotency",
        ),
    )
    op.create_index(
        "ix_platform_raw_snapshots_object_observed",
        "platform_raw_snapshots",
        [
            "organization_id",
            "store_id",
            "resource_type",
            "external_object_id",
            "observed_at",
        ],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_platform_raw_snapshots_object_observed",
        table_name="platform_raw_snapshots",
    )
    op.drop_table("platform_raw_snapshots")
    op.drop_index(
        "ix_platform_sync_checkpoints_freshness",
        table_name="platform_sync_checkpoints",
    )
    op.drop_table("platform_sync_checkpoints")
    op.drop_index(
        "ix_platform_sync_runs_scope_started",
        table_name="platform_sync_runs",
    )
    op.drop_table("platform_sync_runs")
    op.drop_index("ix_platform_warehouses_scope", table_name="platform_warehouses")
    op.drop_table("platform_warehouses")
    op.drop_index(
        "ix_store_platform_identities_scope",
        table_name="store_platform_identities",
    )
    op.drop_table("store_platform_identities")
    op.drop_constraint(
        "uq_stores_id_org_space",
        "stores",
        type_="unique",
    )
