"""建立收入、费用、结算与利润只读观测模型。"""

from collections.abc import Sequence
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0023_finance_observation"
down_revision: str | None = "0022_fulfillment_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _scope() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(40), nullable=False),
    ]


def _constraints(table: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name=f"fk_{table}_business_space_scope", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "organization_id", "business_space_id"],
            ["stores.id", "stores.organization_id", "stores.business_space_id"],
            name=f"fk_{table}_store_scope", ondelete="RESTRICT",
        ),
    ]


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "platform_finance_transactions",
        *_scope(),
        sa.Column("external_operation_id", sa.String(180), nullable=False),
        sa.Column("external_posting_number", sa.String(180)),
        sa.Column("operation_type", sa.String(160), nullable=False),
        sa.Column("operation_name", sa.String(300)),
        sa.Column("transaction_type", sa.String(80)),
        sa.Column("accruals_for_sale", sa.Numeric(18, 2), nullable=False),
        sa.Column("sale_commission", sa.Numeric(18, 2), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("services_json", JSON_DOCUMENT, nullable=False, server_default="[]"),
        sa.Column("items_json", JSON_DOCUMENT, nullable=False, server_default="[]"),
        sa.Column("operation_at", sa.DateTime(timezone=True)),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(), *_constraints("platform_finance_transactions"),
        sa.UniqueConstraint(
            "organization_id", "store_id", "platform_code", "external_operation_id",
            name="uq_platform_finance_transactions_operation",
        ),
    )
    op.create_index(
        "ix_platform_finance_transactions_scope_time",
        "platform_finance_transactions",
        ["organization_id", "business_space_id", "store_id", "operation_at"],
    )
    op.create_table(
        "platform_cash_flows",
        *_scope(),
        sa.Column("period_key", sa.String(100), nullable=False),
        sa.Column("currency_code", sa.String(3)),
        sa.Column("opening_balance", sa.Numeric(18, 2), nullable=False),
        sa.Column("closing_balance", sa.Numeric(18, 2), nullable=False),
        sa.Column("income", sa.Numeric(18, 2), nullable=False),
        sa.Column("expense", sa.Numeric(18, 2), nullable=False),
        sa.Column("details_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(), *_constraints("platform_cash_flows"),
        sa.UniqueConstraint(
            "organization_id", "store_id", "platform_code", "period_key",
            name="uq_platform_cash_flows_period",
        ),
    )
    op.create_index(
        "ix_platform_cash_flows_scope_period", "platform_cash_flows",
        ["organization_id", "business_space_id", "store_id", "period_key"],
    )


def downgrade() -> None:
    op.drop_index("ix_platform_cash_flows_scope_period", table_name="platform_cash_flows")
    op.drop_table("platform_cash_flows")
    op.drop_index("ix_platform_finance_transactions_scope_time", table_name="platform_finance_transactions")
    op.drop_table("platform_finance_transactions")
