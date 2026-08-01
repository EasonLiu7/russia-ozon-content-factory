"""建立可编辑货源业务版本与后续自动化扩展字段。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0028_merchandising_automation"
down_revision: str | None = "0027_product_production_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "master_products",
        sa.Column("automation_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
    )
    op.add_column(
        "product_sources",
        sa.Column("business_data_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
    )
    op.add_column(
        "product_sources",
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "product_sources",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "product_source_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", JSON_DOCUMENT, nullable=False),
        sa.Column("actor_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["source_id"], ["product_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("source_id", "version", name="uq_product_source_revisions_version"),
    )
    op.create_index(
        "ix_product_source_revisions_source_created",
        "product_source_revisions",
        ["source_id", "created_at"],
    )
    op.create_table(
        "pricing_policies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("settings_json", JSON_DOCUMENT, nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["updated_by_account_id"], ["accounts.id"]),
        sa.UniqueConstraint("organization_id", "business_space_id", "platform", name="uq_pricing_policies_scope_platform"),
    )
    op.create_index("ix_pricing_policies_scope", "pricing_policies", ["organization_id", "business_space_id"])
    op.create_table(
        "pricing_shipping_rates",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=40), nullable=False),
        sa.Column("route_code", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("settings_json", JSON_DOCUMENT, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["updated_by_account_id"], ["accounts.id"]),
        sa.UniqueConstraint("organization_id", "business_space_id", "platform", "route_code", name="uq_pricing_shipping_rates_scope_route"),
    )
    op.create_index("ix_pricing_shipping_rates_scope", "pricing_shipping_rates", ["organization_id", "business_space_id"])
    op.create_table(
        "pricing_overrides",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=40), nullable=False),
        sa.Column("settings_json", JSON_DOCUMENT, nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["variant_id"], ["master_variants.id"]),
        sa.ForeignKeyConstraint(["updated_by_account_id"], ["accounts.id"]),
        sa.UniqueConstraint("organization_id", "business_space_id", "variant_id", "platform", name="uq_pricing_overrides_variant_platform"),
    )
    op.create_index("ix_pricing_overrides_variant", "pricing_overrides", ["variant_id"])


def downgrade() -> None:
    op.drop_table("pricing_overrides")
    op.drop_table("pricing_shipping_rates")
    op.drop_table("pricing_policies")
    op.drop_table("product_source_revisions")
    op.drop_column("product_sources", "updated_at")
    op.drop_column("product_sources", "row_version")
    op.drop_column("product_sources", "business_data_json")
    op.drop_column("master_products", "automation_json")
