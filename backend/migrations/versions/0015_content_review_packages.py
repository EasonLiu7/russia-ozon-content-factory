"""建立内容审核记录与不可变内容包。

Revision ID: 0015_content_review_packages
Revises: 0014_content_drafts
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_content_review_packages"
down_revision: str | None = "0014_content_drafts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_content_drafts_account_id", "content_drafts", ["account_id", "id"]
    )
    op.create_table(
        "content_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("content_draft_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("quality_findings_json", sa.JSON(), nullable=False),
        sa.Column("before_version", sa.Integer(), nullable=False),
        sa.Column("after_version", sa.Integer(), nullable=False),
        sa.Column("reviewed_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "content_draft_id"],
            ["content_drafts.account_id", "content_drafts.id"],
            name="fk_content_reviews_account_draft",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_content_reviews_draft_created",
        "content_reviews",
        ["content_draft_id", "created_at"],
    )
    op.create_table(
        "content_packages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("content_draft_id", sa.Uuid(), nullable=False),
        sa.Column("content_draft_version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("frozen_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(
            ["account_id", "content_draft_id"],
            ["content_drafts.account_id", "content_drafts.id"],
            name="fk_content_packages_account_draft",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "account_id", "content_draft_id", name="uq_content_packages_account_draft"
        ),
        sa.UniqueConstraint(
            "account_id", "idempotency_key", name="uq_content_packages_account_idempotency"
        ),
    )
    op.create_index(
        "ix_content_packages_product_created",
        "content_packages",
        ["account_id", "source_product_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_content_packages_product_created", table_name="content_packages")
    op.drop_table("content_packages")
    op.drop_index("ix_content_reviews_draft_created", table_name="content_reviews")
    op.drop_table("content_reviews")
    op.drop_constraint("uq_content_drafts_account_id", "content_drafts", type_="unique")
