"""建立 Ozon 互动、健康和分析只读观测模型。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0024_insight_observation"
down_revision: str | None = "0023_finance_observation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
JSON_DOCUMENT = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "platform_insight_observations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(40), nullable=False),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("external_key", sa.String(200), nullable=False),
        sa.Column("label", sa.String(300), nullable=False),
        sa.Column("status", sa.String(80)),
        sa.Column("numeric_value", sa.Numeric(24, 4)),
        sa.Column("details_json", JSON_DOCUMENT, nullable=False, server_default="{}"),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["business_space_id", "organization_id"],
            ["business_spaces.id", "business_spaces.organization_id"],
            name="fk_platform_insight_observations_business_space_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "organization_id", "business_space_id"],
            ["stores.id", "stores.organization_id", "stores.business_space_id"],
            name="fk_platform_insight_observations_store_scope",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "organization_id", "store_id", "platform_code", "source_type", "external_key",
            name="uq_platform_insight_observations_key",
        ),
    )
    op.create_index(
        "ix_platform_insight_observations_scope_source",
        "platform_insight_observations",
        ["organization_id", "business_space_id", "store_id", "source_type", "observed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_platform_insight_observations_scope_source",
        table_name="platform_insight_observations",
    )
    op.drop_table("platform_insight_observations")
