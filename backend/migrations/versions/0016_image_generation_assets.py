"""建立 AI 图片生成任务、资产、审核与冻结包。

Revision ID: 0016_image_generation_assets
Revises: 0015_content_review_packages
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_image_generation_assets"
down_revision: str | None = "0015_content_review_packages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_content_packages_account_id",
        "content_packages",
        ["account_id", "id"],
    )
    op.create_table(
        "image_generation_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("content_package_id", sa.Uuid(), nullable=False),
        sa.Column("sku_id", sa.Uuid(), nullable=True),
        sa.Column("image_type", sa.String(24), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.String(80), nullable=False),
        sa.Column("provider_profile", sa.String(80), nullable=False),
        sa.Column("provider_model", sa.String(120), nullable=False),
        sa.Column("size", sa.String(32), nullable=False),
        sa.Column("quality", sa.String(24), nullable=False),
        sa.Column("output_format", sa.String(16), nullable=False),
        sa.Column("estimated_cost_microunits", sa.BigInteger(), nullable=False),
        sa.Column("price_currency", sa.String(3), nullable=False),
        sa.Column("price_version", sa.String(80), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("failure_code", sa.String(120), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'PROCESSING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_image_generation_jobs_status",
        ),
        sa.CheckConstraint(
            "image_type IN ('MAIN', 'DETAIL', 'LIFESTYLE', 'SELLING_POINT', 'SIZE', 'SKU')",
            name="ck_image_generation_jobs_type",
        ),
        sa.CheckConstraint(
            "quantity >= 1 AND quantity <= 20", name="ck_image_generation_jobs_quantity"
        ),
        sa.CheckConstraint(
            "estimated_cost_microunits > 0", name="ck_image_generation_jobs_cost"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_image_jobs_account_product",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "content_package_id"],
            ["content_packages.account_id", "content_packages.id"],
            name="fk_image_jobs_account_content_package",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_image_jobs_account_product_sku",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "id", name="uq_image_generation_jobs_account_id"),
        sa.UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_image_generation_jobs_account_idempotency",
        ),
    )
    op.create_index(
        "ix_image_generation_jobs_product_created",
        "image_generation_jobs",
        ["account_id", "source_product_id", "created_at"],
    )
    op.create_table(
        "generated_image_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("generation_job_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("sha256_hex", sa.String(64), nullable=False),
        sa.Column("content_type", sa.String(32), nullable=False),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("width_px", sa.Integer(), nullable=True),
        sa.Column("height_px", sa.Integer(), nullable=True),
        sa.Column("provider_response_digest", sa.String(64), nullable=False),
        sa.Column("quality_findings_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version >= 1", name="ck_generated_image_assets_version"),
        sa.CheckConstraint("byte_size > 0", name="ck_generated_image_assets_byte_size"),
        sa.CheckConstraint(
            "status IN ('GENERATED', 'APPROVED', 'REJECTED', 'FROZEN')",
            name="ck_generated_image_assets_status",
        ),
        sa.CheckConstraint("row_version >= 1", name="ck_generated_image_assets_row_version"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "generation_job_id"],
            ["image_generation_jobs.account_id", "image_generation_jobs.id"],
            name="fk_generated_assets_account_job",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "id", name="uq_generated_image_assets_account_id"),
        sa.UniqueConstraint(
            "account_id",
            "generation_job_id",
            "version",
            name="uq_generated_image_assets_job_version",
        ),
    )
    op.create_index(
        "ix_generated_image_assets_job_created",
        "generated_image_assets",
        ["generation_job_id", "created_at"],
    )
    op.create_table(
        "image_asset_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("image_asset_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("findings_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("before_version", sa.Integer(), nullable=False),
        sa.Column("after_version", sa.Integer(), nullable=False),
        sa.Column("reviewed_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "decision IN ('APPROVE', 'REJECT')", name="ck_image_reviews_decision"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "image_asset_id"],
            ["generated_image_assets.account_id", "generated_image_assets.id"],
            name="fk_image_reviews_account_asset",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_image_asset_reviews_asset_created",
        "image_asset_reviews",
        ["image_asset_id", "created_at"],
    )
    op.create_table(
        "image_asset_packages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("content_package_id", sa.Uuid(), nullable=False),
        sa.Column("image_asset_id", sa.Uuid(), nullable=False),
        sa.Column("image_asset_version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("frozen_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "image_asset_version >= 1", name="ck_image_asset_packages_version"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "content_package_id"],
            ["content_packages.account_id", "content_packages.id"],
            name="fk_image_packages_account_content_package",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "image_asset_id"],
            ["generated_image_assets.account_id", "generated_image_assets.id"],
            name="fk_image_packages_account_asset",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "id", name="uq_image_asset_packages_account_id"),
        sa.UniqueConstraint(
            "account_id", "image_asset_id", name="uq_image_asset_packages_account_asset"
        ),
        sa.UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_image_asset_packages_account_idempotency",
        ),
    )
    op.create_index(
        "ix_image_asset_packages_product_created",
        "image_asset_packages",
        ["account_id", "source_product_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_image_asset_packages_product_created", table_name="image_asset_packages"
    )
    op.drop_table("image_asset_packages")
    op.drop_index("ix_image_asset_reviews_asset_created", table_name="image_asset_reviews")
    op.drop_table("image_asset_reviews")
    op.drop_index(
        "ix_generated_image_assets_job_created", table_name="generated_image_assets"
    )
    op.drop_table("generated_image_assets")
    op.drop_index(
        "ix_image_generation_jobs_product_created", table_name="image_generation_jobs"
    )
    op.drop_table("image_generation_jobs")
    op.drop_constraint(
        "uq_content_packages_account_id",
        "content_packages",
        type_="unique",
    )
