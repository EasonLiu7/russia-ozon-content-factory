"""建立版本化货源采集策略和运行记录。

Revision ID: 0013_source_collection_rules
Revises: 0012_source_intake
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_source_collection_rules"
down_revision: str | None = "0012_source_intake"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_collection_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("conditions_json", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_source_collection_rules_version"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_source_collection_rules_account"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "id", name="uq_source_collection_rules_account_id"),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_source_collection_rules_idempotency"),
    )
    op.create_index("ix_source_collection_rules_account_created", "source_collection_rules", ["account_id", "created_at"])
    op.create_table(
        "source_collection_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("max_items", sa.Integer(), nullable=False),
        sa.Column("accepted_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rejected_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "rule_id"],
            ["source_collection_rules.account_id", "source_collection_rules.id"],
            name="fk_source_collection_runs_rule",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "id", name="uq_source_collection_runs_account_id"),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_source_collection_runs_idempotency"),
    )
    op.create_index("ix_source_collection_runs_account_created", "source_collection_runs", ["account_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_source_collection_runs_account_created", table_name="source_collection_runs")
    op.drop_table("source_collection_runs")
    op.drop_index("ix_source_collection_rules_account_created", table_name="source_collection_rules")
    op.drop_table("source_collection_rules")

