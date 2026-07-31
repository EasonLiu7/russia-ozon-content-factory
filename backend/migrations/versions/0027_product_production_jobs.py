"""建立商品生产批量任务、逐项结果与负责人字段。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0027_product_production_jobs"
down_revision: str | None = "0026_merchandising_master_data"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("master_products", sa.Column("assignee_account_id", sa.Uuid()))
    op.create_foreign_key(
        "fk_master_products_assignee",
        "master_products",
        "accounts",
        ["assignee_account_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "product_production_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("parameters_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("requested_count", sa.Integer(), nullable=False),
        sa.Column("succeeded_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("actor_account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name="fk_product_production_jobs_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["actor_account_id"], ["accounts.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "organization_id",
            "business_space_id",
            "idempotency_key",
            name="uq_product_production_jobs_idempotency",
        ),
    )
    op.create_index(
        "ix_product_production_jobs_scope_created",
        "product_production_jobs",
        ["organization_id", "business_space_id", "created_at"],
    )
    op.create_table(
        "product_production_job_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("requested_product_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("output_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["job_id"], ["product_production_jobs.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("job_id", "sequence", name="uq_product_production_job_items_sequence"),
    )
    op.create_index("ix_product_production_job_items_job", "product_production_job_items", ["job_id"])


def downgrade() -> None:
    op.drop_table("product_production_job_items")
    op.drop_table("product_production_jobs")
    op.drop_constraint("fk_master_products_assignee", "master_products", type_="foreignkey")
    op.drop_column("master_products", "assignee_account_id")
