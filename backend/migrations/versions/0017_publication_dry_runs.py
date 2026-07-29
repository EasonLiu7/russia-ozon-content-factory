"""建立刊登 Dry-run 快照与校验记录。

Revision ID: 0017_publication_dry_runs
Revises: 0016_image_generation_assets
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_publication_dry_runs"
down_revision: str | None = "0016_image_generation_assets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "publication_dry_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("content_package_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(24), nullable=False),
        sa.Column("store_reference", sa.String(120), nullable=False),
        sa.Column("category_id", sa.String(120), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("validation_json", sa.JSON(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("platform IN ('OZON')", name="ck_publication_dry_runs_platform"),
        sa.CheckConstraint(
            "status IN ('READY', 'BLOCKED')",
            name="ck_publication_dry_runs_status",
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_publication_dry_runs_idempotency",
        ),
    )
    op.create_index(
        "ix_publication_dry_runs_product_created",
        "publication_dry_runs",
        ["account_id", "source_product_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_publication_dry_runs_product_created",
        table_name="publication_dry_runs",
    )
    op.drop_table("publication_dry_runs")
