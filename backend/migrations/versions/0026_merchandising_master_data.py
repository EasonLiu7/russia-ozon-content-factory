"""建立商品主数据、货源、平台映射、定价与待刊登商品包。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0026_merchandising_master_data"
down_revision: str | None = "0025_automation_suggestions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _scope_columns() -> list[sa.Column]:
    return [
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
    ]


def _scope_fk(name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["business_space_id", "organization_id"],
        ["business_spaces.id", "business_spaces.organization_id"],
        name=name,
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.create_table(
        "master_products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        *_scope_columns(),
        sa.Column("product_code", sa.String(80), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("brand", sa.String(160)),
        sa.Column("default_language", sa.String(16), nullable=False, server_default="zh-CN"),
        sa.Column("status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_master_products_scope"),
        sa.ForeignKeyConstraint(["created_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "business_space_id", "product_code", name="uq_master_products_scope_code"),
    )
    op.create_index("ix_master_products_scope_status", "master_products", ["organization_id", "business_space_id", "status"])
    op.create_table(
        "master_variants",
        sa.Column("id", sa.Uuid(), primary_key=True), *_scope_columns(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("sku_code", sa.String(100), nullable=False),
        sa.Column("option_values_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("barcode", sa.String(80)),
        sa.Column("status", sa.String(24), nullable=False, server_default="ACTIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_master_variants_scope"),
        sa.ForeignKeyConstraint(["product_id"], ["master_products.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "business_space_id", "sku_code", name="uq_master_variants_scope_sku"),
    )
    op.create_index("ix_master_variants_product", "master_variants", ["product_id"])
    op.create_table(
        "product_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True), *_scope_columns(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("revision_type", sa.String(40), nullable=False),
        sa.Column("snapshot_json", JSON_DOCUMENT, nullable=False),
        sa.Column("actor_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_product_revisions_scope"),
        sa.ForeignKeyConstraint(["product_id"], ["master_products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_account_id"], ["accounts.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_product_revisions_product_created", "product_revisions", ["product_id", "created_at"])
    op.create_table(
        "product_sources",
        sa.Column("id", sa.Uuid(), primary_key=True), *_scope_columns(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("external_id", sa.String(160), nullable=False),
        sa.Column("url", sa.Text()),
        sa.Column("supplier_name", sa.String(240)),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("purchase_price", sa.Numeric(18, 4)),
        sa.Column("currency", sa.String(8), nullable=False, server_default="CNY"),
        sa.Column("source_snapshot_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_product_sources_scope"),
        sa.ForeignKeyConstraint(["product_id"], ["master_products.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "business_space_id", "source_type", "external_id", name="uq_product_sources_external"),
    )
    op.create_index("ix_product_sources_product", "product_sources", ["product_id", "is_primary"])
    op.create_table(
        "platform_mappings",
        sa.Column("id", sa.Uuid(), primary_key=True), *_scope_columns(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("category_id", sa.String(120), nullable=False),
        sa.Column("type_id", sa.String(120)),
        sa.Column("attributes_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("packaging_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("compliance_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("rule_version", sa.String(40), nullable=False, server_default="manual-v1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_platform_mappings_scope"),
        sa.ForeignKeyConstraint(["product_id"], ["master_products.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "business_space_id", "product_id", "platform", name="uq_platform_mappings_product"),
    )
    op.create_table(
        "pricing_quotes",
        sa.Column("id", sa.Uuid(), primary_key=True), *_scope_columns(),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("recommended_price", sa.Numeric(18, 2), nullable=False),
        sa.Column("calculation_json", JSON_DOCUMENT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_pricing_quotes_scope"),
        sa.ForeignKeyConstraint(["variant_id"], ["master_variants.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_pricing_quotes_variant_created", "pricing_quotes", ["variant_id", "created_at"])
    op.create_table(
        "listing_ready_packages",
        sa.Column("id", sa.Uuid(), primary_key=True), *_scope_columns(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payload_json", JSON_DOCUMENT, nullable=False),
        sa.Column("validation_json", JSON_DOCUMENT, nullable=False),
        sa.Column("dependency_snapshot_json", JSON_DOCUMENT, nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("frozen_at", sa.DateTime(timezone=True)),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _scope_fk("fk_listing_ready_packages_scope"),
        sa.ForeignKeyConstraint(["product_id"], ["master_products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "business_space_id", "digest", name="uq_listing_ready_packages_digest"),
    )
    op.create_index("ix_listing_packages_product_status", "listing_ready_packages", ["product_id", "status"])


def downgrade() -> None:
    op.drop_table("listing_ready_packages")
    op.drop_table("pricing_quotes")
    op.drop_table("platform_mappings")
    op.drop_table("product_sources")
    op.drop_table("product_revisions")
    op.drop_table("master_variants")
    op.drop_table("master_products")
