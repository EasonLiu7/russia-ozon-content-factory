"""建立绑定冻结事实包的俄语内容草稿。

Revision ID: 0014_content_drafts
Revises: 0013_source_collection_rules
"""

from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "0014_content_drafts"
down_revision: str | None = "0013_source_collection_rules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "content_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("fact_package_id", sa.Uuid(), nullable=False),
        sa.Column("fact_package_version", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("provider_mode", sa.String(32), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("bullets_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("specifications_json", sa.JSON(), nullable=False),
        sa.Column("blockers_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_content_drafts_version"),
        sa.CheckConstraint("row_version >= 1", name="ck_content_drafts_row_version"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_content_drafts_account_product",
        ),
        sa.ForeignKeyConstraint(["fact_package_id"], ["fact_packages.id"], name="fk_content_drafts_fact_package"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "source_product_id", "version", name="uq_content_drafts_product_version"),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_content_drafts_account_idempotency"),
    )
    op.create_index("ix_content_drafts_product_created", "content_drafts", ["account_id", "source_product_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_content_drafts_product_created", table_name="content_drafts")
    op.drop_table("content_drafts")

