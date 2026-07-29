"""建立货源链接采集任务与本地采集器交接记录。

Revision ID: 0012_source_intake
Revises: 0011_evidence_ledger
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0012_source_intake"
down_revision: str | None = "0011_evidence_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_intake_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("mode", sa.String(length=7), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("accepted_count", sa.Integer(), nullable=False),
        sa.Column("failed_count", sa.Integer(), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("total_count >= 1", name="ck_source_intake_tasks_total_count"),
        sa.CheckConstraint(
            "accepted_count >= 0 AND failed_count >= 0",
            name="ck_source_intake_tasks_counts",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_source_intake_tasks_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name="fk_source_intake_tasks_account",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_intake_tasks"),
        sa.UniqueConstraint("account_id", "id", name="uq_source_intake_tasks_account_id"),
        sa.UniqueConstraint(
            "account_id", "idempotency_key", name="uq_source_intake_tasks_account_idempotency"
        ),
    )
    op.create_index(
        "ix_source_intake_tasks_account_created",
        "source_intake_tasks",
        ["account_id", "created_at"],
    )
    op.create_table(
        "source_intake_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("submitted_url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=True),
        sa.Column("source_platform", sa.String(length=20), nullable=True),
        sa.Column("supplier_product_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=True),
        sa.Column("snapshot_id", sa.Uuid(), nullable=True),
        sa.Column("failure_code", sa.String(length=120), nullable=True),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("position >= 0", name="ck_source_intake_items_position"),
        sa.CheckConstraint("row_version >= 1", name="ck_source_intake_items_row_version"),
        sa.ForeignKeyConstraint(
            ["account_id", "task_id"],
            ["source_intake_tasks.account_id", "source_intake_tasks.id"],
            name="fk_source_intake_items_account_task",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_source_intake_items_account_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_source_intake_items_account_snapshot",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source_intake_items"),
        sa.UniqueConstraint("task_id", "position", name="uq_source_intake_items_task_position"),
    )
    op.create_index(
        "ix_source_intake_items_task_status",
        "source_intake_items",
        ["task_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_source_intake_items_task_status", table_name="source_intake_items")
    op.drop_table("source_intake_items")
    op.drop_index("ix_source_intake_tasks_account_created", table_name="source_intake_tasks")
    op.drop_table("source_intake_tasks")

