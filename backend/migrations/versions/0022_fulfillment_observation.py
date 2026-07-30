"""建立订单、履约、取消、退货与退款只读观测模型。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0022_fulfillment_observation"
down_revision: str | None = "0021_commerce_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _scope() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(length=40), nullable=False),
    ]


def _constraints(table: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name=f"fk_{table}_business_space_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "organization_id", "business_space_id"],
            ["stores.id", "stores.organization_id", "stores.business_space_id"],
            name=f"fk_{table}_store_scope",
            ondelete="RESTRICT",
        ),
    ]


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "platform_orders",
        *_scope(),
        sa.Column("external_posting_number", sa.String(length=180), nullable=False),
        sa.Column("external_order_id", sa.String(length=180)),
        sa.Column("fulfillment_mode", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=80), nullable=False),
        sa.Column("substatus", sa.String(length=100)),
        sa.Column("cancellation_reason", sa.String(length=500)),
        sa.Column("in_process_at", sa.DateTime(timezone=True)),
        sa.Column("shipment_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("products_json", JSON_DOCUMENT, nullable=False, server_default="[]"),
        sa.Column("financial_json", JSON_DOCUMENT, nullable=False, server_default="[]"),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        *_constraints("platform_orders"),
        sa.UniqueConstraint(
            "organization_id", "store_id", "platform_code",
            "external_posting_number", name="uq_platform_orders_posting",
        ),
    )
    op.create_index(
        "ix_platform_orders_scope_status", "platform_orders",
        ["organization_id", "business_space_id", "store_id", "status", "observed_at"],
    )
    op.create_table(
        "platform_return_cases",
        *_scope(),
        sa.Column("external_return_id", sa.String(length=180), nullable=False),
        sa.Column("external_posting_number", sa.String(length=180)),
        sa.Column("status", sa.String(length=100), nullable=False),
        sa.Column("return_reason", sa.String(length=500)),
        sa.Column("return_date", sa.DateTime(timezone=True)),
        sa.Column("refund_amount", sa.Numeric(18, 2)),
        sa.Column("currency_code", sa.String(length=3)),
        sa.Column("details_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        *_constraints("platform_return_cases"),
        sa.UniqueConstraint(
            "organization_id", "store_id", "platform_code",
            "external_return_id", name="uq_platform_return_cases_external_id",
        ),
    )
    op.create_index(
        "ix_platform_return_cases_scope_status", "platform_return_cases",
        ["organization_id", "business_space_id", "store_id", "status", "observed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_platform_return_cases_scope_status", table_name="platform_return_cases")
    op.drop_table("platform_return_cases")
    op.drop_index("ix_platform_orders_scope_status", table_name="platform_orders")
    op.drop_table("platform_orders")
