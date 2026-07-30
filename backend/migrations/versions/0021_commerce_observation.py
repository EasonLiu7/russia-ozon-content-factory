"""建立价格、库存和促销只读观测模型。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0021_commerce_observation"
down_revision: str | None = "0020_platform_catalog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _scope_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(length=40), nullable=False),
    ]


def _scope_constraints(table: str) -> list[sa.ForeignKeyConstraint]:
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
    ]


def upgrade() -> None:
    op.create_table(
        "platform_product_prices",
        *_scope_columns(),
        sa.Column("external_product_id", sa.String(length=160), nullable=False),
        sa.Column("external_offer_id", sa.String(length=220)),
        sa.Column("currency_code", sa.String(length=3)),
        sa.Column("retail_price", sa.Numeric(18, 2)),
        sa.Column("marketing_price", sa.Numeric(18, 2)),
        sa.Column("old_price", sa.Numeric(18, 2)),
        sa.Column("min_price", sa.Numeric(18, 2)),
        sa.Column(
            "commissions_json", JSON_DOCUMENT, nullable=False, server_default="[]"
        ),
        sa.Column(
            "marketing_actions_json",
            JSON_DOCUMENT,
            nullable=False,
            server_default="{}",
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        *_scope_constraints("platform_product_prices"),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_product_id",
            name="uq_platform_product_prices_external_id",
        ),
    )
    op.create_index(
        "ix_platform_product_prices_scope",
        "platform_product_prices",
        ["organization_id", "business_space_id", "store_id", "observed_at"],
    )
    op.create_table(
        "platform_inventory_balances",
        *_scope_columns(),
        sa.Column("external_product_id", sa.String(length=160), nullable=False),
        sa.Column("external_offer_id", sa.String(length=220)),
        sa.Column("external_sku_id", sa.String(length=160), nullable=False),
        sa.Column("stock_type", sa.String(length=40), nullable=False),
        sa.Column("present_quantity", sa.Integer(), nullable=False),
        sa.Column("reserved_quantity", sa.Integer(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        *_scope_constraints("platform_inventory_balances"),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_product_id",
            "external_sku_id",
            "stock_type",
            name="uq_platform_inventory_balances_identity",
        ),
        sa.CheckConstraint(
            "present_quantity >= 0 AND reserved_quantity >= 0",
            name="ck_platform_inventory_balances_quantities",
        ),
    )
    op.create_index(
        "ix_platform_inventory_balances_scope",
        "platform_inventory_balances",
        ["organization_id", "business_space_id", "store_id", "observed_at"],
    )
    op.create_table(
        "platform_promotions",
        *_scope_columns(),
        sa.Column("external_action_id", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True)),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column(
            "participating_products_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "potential_products_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "details_json", JSON_DOCUMENT, nullable=False, server_default="{}"
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        *_scope_constraints("platform_promotions"),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_action_id",
            name="uq_platform_promotions_external_id",
        ),
    )
    op.create_index(
        "ix_platform_promotions_scope",
        "platform_promotions",
        ["organization_id", "business_space_id", "store_id", "ends_at"],
    )


def downgrade() -> None:
    for table, index in (
        ("platform_promotions", "ix_platform_promotions_scope"),
        ("platform_inventory_balances", "ix_platform_inventory_balances_scope"),
        ("platform_product_prices", "ix_platform_product_prices_scope"),
    ):
        op.drop_index(index, table_name=table)
        op.drop_table(table)
