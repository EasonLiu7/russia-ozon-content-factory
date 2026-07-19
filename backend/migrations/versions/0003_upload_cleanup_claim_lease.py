"""为上传清理增加可恢复租约与 fencing token。"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "0003_upload_cleanup_claim_lease"
down_revision: str | None = "0002_upload_batches_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "upload_items",
        sa.Column("cleanup_claimed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "upload_items",
        sa.Column("cleanup_claim_token", sa.Uuid(), nullable=True),
    )
    op.create_check_constraint(
        "ck_upload_items_cleanup_claim_pair",
        "upload_items",
        "(cleanup_claimed_at IS NULL AND cleanup_claim_token IS NULL) OR "
        "(cleanup_claimed_at IS NOT NULL AND cleanup_claim_token IS NOT NULL)",
    )
    op.create_index(
        "ix_upload_items_cleanup_claim",
        "upload_items",
        ["status", "cleanup_claimed_at", "cleanup_attempts"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_upload_items_cleanup_claim", table_name="upload_items")
    op.drop_constraint(
        "ck_upload_items_cleanup_claim_pair", "upload_items", type_="check"
    )
    op.drop_column("upload_items", "cleanup_claim_token")
    op.drop_column("upload_items", "cleanup_claimed_at")
