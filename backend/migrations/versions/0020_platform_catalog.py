"""建立平台商品、SKU、属性、媒体和审核状态模型。

Revision ID: 0020_platform_catalog
Revises: 0019_operations_sync_foundation
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_platform_catalog"
down_revision: str | None = "0019_operations_sync_foundation"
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
    op.create_table(
        "platform_products",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("external_product_id", sa.String(160), nullable=False),
        sa.Column("external_offer_id", sa.String(200), nullable=False),
        sa.Column("name", sa.String(1000), nullable=False),
        sa.Column("description_category_id", sa.String(160), nullable=True),
        sa.Column("type_id", sa.String(160), nullable=True),
        sa.Column("visibility", sa.String(80), nullable=True),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("moderation_status", sa.String(80), nullable=True),
        sa.Column("moderation_message", sa.String(1000), nullable=True),
        sa.Column("barcodes_json", sa.JSON(), nullable=False),
        sa.Column("attributes_json", sa.JSON(), nullable=False),
        sa.Column("media_json", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_sync_run_id", sa.Uuid(), nullable=False),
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
        *_scope_foreign_keys("platform_products"),
        sa.ForeignKeyConstraint(
            [
                "last_sync_run_id",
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
            name="fk_platform_products_last_sync_run_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            "store_id",
            name="uq_platform_products_id_scope",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_product_id",
            name="uq_platform_products_external_id",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_offer_id",
            name="uq_platform_products_offer_id",
        ),
    )
    op.create_index(
        "ix_platform_products_scope_moderation",
        "platform_products",
        [
            "organization_id",
            "business_space_id",
            "store_id",
            "moderation_status",
        ],
    )
    op.create_table(
        "platform_product_variants",
        sa.Column("id", sa.Uuid(), nullable=False),
        *_scope_columns(),
        sa.Column("platform_product_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("external_sku_id", sa.String(160), nullable=False),
        sa.Column("variant_kind", sa.String(80), nullable=True),
        sa.Column("source_json", sa.JSON(), nullable=False),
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
        *_scope_foreign_keys("platform_product_variants"),
        sa.ForeignKeyConstraint(
            ["platform_product_id", "organization_id", "business_space_id", "store_id"],
            [
                "platform_products.id",
                "platform_products.organization_id",
                "platform_products.business_space_id",
                "platform_products.store_id",
            ],
            name="fk_platform_product_variants_product_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "store_id",
            "platform_code",
            "external_sku_id",
            name="uq_platform_product_variants_external_sku",
        ),
    )
    op.create_index(
        "ix_platform_product_variants_product",
        "platform_product_variants",
        ["organization_id", "business_space_id", "store_id", "platform_product_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_platform_product_variants_product",
        table_name="platform_product_variants",
    )
    op.drop_table("platform_product_variants")
    op.drop_index(
        "ix_platform_products_scope_moderation",
        table_name="platform_products",
    )
    op.drop_table("platform_products")
