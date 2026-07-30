"""建立自动化建议与人工决策审计模型。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0025_automation_suggestions"
down_revision: str | None = "0024_insight_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "automation_suggestions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("suggestion_key", sa.String(160), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("rationale", sa.String(1200), nullable=False),
        sa.Column("proposed_action", sa.String(1200), nullable=False),
        sa.Column("risk_level", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PROPOSED"),
        sa.Column("source_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("external_write", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("execution_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name="fk_automation_suggestions_business_space_scope",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "id", "organization_id", "business_space_id",
            name="uq_automation_suggestions_id_scope",
        ),
        sa.UniqueConstraint(
            "organization_id", "business_space_id", "suggestion_key",
            name="uq_automation_suggestions_key",
        ),
        sa.CheckConstraint(
            "status IN ('PROPOSED', 'APPROVED', 'REJECTED', 'EXPIRED')",
            name="ck_automation_suggestions_status",
        ),
    )
    op.create_index(
        "ix_automation_suggestions_scope_status",
        "automation_suggestions",
        ["organization_id", "business_space_id", "status", "created_at"],
    )
    op.create_table(
        "automation_suggestion_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("suggestion_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(1000)),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("decided_by_account_id", sa.Uuid(), nullable=False),
        sa.Column("external_write", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name="fk_automation_suggestion_decisions_business_space_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["suggestion_id", "organization_id", "business_space_id"],
            ["automation_suggestions.id", "automation_suggestions.organization_id", "automation_suggestions.business_space_id"],
            name="fk_automation_suggestion_decisions_suggestion_scope",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "organization_id", "idempotency_key",
            name="uq_automation_suggestion_decisions_idempotency",
        ),
    )


def downgrade() -> None:
    op.drop_table("automation_suggestion_decisions")
    op.drop_index("ix_automation_suggestions_scope_status", table_name="automation_suggestions")
    op.drop_table("automation_suggestions")
