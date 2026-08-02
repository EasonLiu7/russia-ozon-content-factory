"""建立可复用选品项目、运行结果池与候选商品认领底座。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0029_selection_workbench"
down_revision: str | None = "0028_merchandising_automation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _scope_foreign_key(table_name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["business_space_id", "organization_id"],
        ["business_spaces.id", "business_spaces.organization_id"],
        name=f"fk_{table_name}_business_space_scope",
        ondelete="RESTRICT",
    )


def upgrade() -> None:
    op.create_table(
        "selection_projects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("target_market", sa.String(length=80), nullable=False),
        sa.Column("target_platform", sa.String(length=40), nullable=False),
        sa.Column("presets_json", JSON_DOCUMENT, nullable=False),
        sa.Column("conditions_json", JSON_DOCUMENT, nullable=False),
        sa.Column("gates_json", JSON_DOCUMENT, nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')",
            name="ck_selection_projects_status",
        ),
        sa.CheckConstraint(
            "row_version >= 1",
            name="ck_selection_projects_row_version",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_selection_projects_organization",
            ondelete="RESTRICT",
        ),
        _scope_foreign_key("selection_projects"),
        sa.ForeignKeyConstraint(
            ["created_by_account_id"],
            ["accounts.id"],
            name="fk_selection_projects_created_by",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_selection_projects_id_scope",
        ),
    )
    op.create_index(
        "ix_selection_projects_scope_status",
        "selection_projects",
        ["organization_id", "business_space_id", "status", "updated_at"],
    )

    op.create_table(
        "selection_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("project_version", sa.Integer(), nullable=False),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default="RUNNING"
        ),
        sa.Column("project_snapshot_json", JSON_DOCUMENT, nullable=False),
        sa.Column("coverage_json", JSON_DOCUMENT, nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("recommended_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("watch_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("eliminated_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_selection_runs_status",
        ),
        sa.CheckConstraint(
            "project_version >= 1 AND row_version >= 1",
            name="ck_selection_runs_versions",
        ),
        sa.CheckConstraint(
            "total_count >= 0 AND recommended_count >= 0 "
            "AND watch_count >= 0 AND eliminated_count >= 0",
            name="ck_selection_runs_counts",
        ),
        sa.CheckConstraint(
            "total_count = recommended_count + watch_count + eliminated_count",
            name="ck_selection_runs_count_total",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_selection_runs_organization",
            ondelete="RESTRICT",
        ),
        _scope_foreign_key("selection_runs"),
        sa.ForeignKeyConstraint(
            ["project_id", "organization_id", "business_space_id"],
            [
                "selection_projects.id",
                "selection_projects.organization_id",
                "selection_projects.business_space_id",
            ],
            name="fk_selection_runs_project_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_account_id"],
            ["accounts.id"],
            name="fk_selection_runs_created_by",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_selection_runs_id_scope",
        ),
    )
    op.create_index(
        "ix_selection_runs_scope_project_created",
        "selection_runs",
        ["organization_id", "business_space_id", "project_id", "created_at"],
    )

    op.create_table(
        "candidate_products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.String(length=40), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("canonical_key", sa.String(length=240), nullable=False),
        sa.Column("evidence_json", JSON_DOCUMENT, nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("claimed_master_product_id", sa.Uuid(), nullable=True),
        sa.Column("claim_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("claim_request_digest", sa.String(length=64), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "source_kind = '1688_CAPTURE_SNAPSHOT'",
            name="ck_candidate_products_source_kind",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'CLAIMED')",
            name="ck_candidate_products_status",
        ),
        sa.CheckConstraint(
            "row_version >= 1",
            name="ck_candidate_products_row_version",
        ),
        sa.CheckConstraint(
            "(claim_idempotency_key IS NULL AND claim_request_digest IS NULL) OR "
            "(claim_idempotency_key IS NOT NULL AND claim_request_digest IS NOT NULL)",
            name="ck_candidate_products_claim_idempotency_pair",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_candidate_products_organization",
            ondelete="RESTRICT",
        ),
        _scope_foreign_key("candidate_products"),
        sa.ForeignKeyConstraint(
            ["source_product_id"],
            ["source_products.id"],
            name="fk_candidate_products_source_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["capture_snapshots.id"],
            name="fk_candidate_products_snapshot",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["claimed_master_product_id"],
            ["master_products.id"],
            name="fk_candidate_products_claimed_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_account_id"],
            ["accounts.id"],
            name="fk_candidate_products_created_by",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_candidate_products_id_scope",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "business_space_id",
            "source_kind",
            "source_product_id",
            name="uq_candidate_products_scope_source",
        ),
        sa.UniqueConstraint(
            "organization_id",
            "business_space_id",
            "claim_idempotency_key",
            name="uq_candidate_products_scope_claim_key",
        ),
    )
    op.create_index(
        "ix_candidate_products_scope_status",
        "candidate_products",
        ["organization_id", "business_space_id", "status", "updated_at"],
    )

    op.create_table(
        "selection_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.String(length=40), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=1000), nullable=False),
        sa.Column("thumbnail_url", sa.Text(), nullable=True),
        sa.Column("supplier_name", sa.String(length=240), nullable=True),
        sa.Column("purchase_price", sa.Numeric(18, 2), nullable=True),
        sa.Column("score", sa.Numeric(5, 2), nullable=False),
        sa.Column("classification", sa.String(length=24), nullable=False),
        sa.Column("evidence_json", JSON_DOCUMENT, nullable=False),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("claimed_master_product_id", sa.Uuid(), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "source_kind = '1688_CAPTURE_SNAPSHOT'",
            name="ck_selection_results_source_kind",
        ),
        sa.CheckConstraint(
            "purchase_price IS NULL OR purchase_price >= 0",
            name="ck_selection_results_purchase_price",
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 100",
            name="ck_selection_results_score",
        ),
        sa.CheckConstraint(
            "classification IN ('RECOMMENDED', 'WATCH', 'ELIMINATED')",
            name="ck_selection_results_classification",
        ),
        sa.CheckConstraint(
            "row_version >= 1",
            name="ck_selection_results_row_version",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_selection_results_organization",
            ondelete="RESTRICT",
        ),
        _scope_foreign_key("selection_results"),
        sa.ForeignKeyConstraint(
            ["run_id", "organization_id", "business_space_id"],
            [
                "selection_runs.id",
                "selection_runs.organization_id",
                "selection_runs.business_space_id",
            ],
            name="fk_selection_results_run_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id", "organization_id", "business_space_id"],
            [
                "candidate_products.id",
                "candidate_products.organization_id",
                "candidate_products.business_space_id",
            ],
            name="fk_selection_results_candidate_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_product_id"],
            ["source_products.id"],
            name="fk_selection_results_source_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["capture_snapshots.id"],
            name="fk_selection_results_snapshot",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["claimed_master_product_id"],
            ["master_products.id"],
            name="fk_selection_results_claimed_product",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "run_id",
            "source_product_id",
            "snapshot_id",
            name="uq_selection_results_run_source_snapshot",
        ),
    )
    op.create_index(
        "ix_selection_results_run_classification",
        "selection_results",
        ["run_id", "classification", "score"],
    )
    op.create_index(
        "ix_selection_results_scope_retention",
        "selection_results",
        ["organization_id", "business_space_id", "retention_until"],
    )


def downgrade() -> None:
    op.drop_table("selection_results")
    op.drop_table("candidate_products")
    op.drop_table("selection_runs")
    op.drop_table("selection_projects")
