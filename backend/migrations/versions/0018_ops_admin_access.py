"""增加独立 OPS 系统管理员权限位。

Revision ID: 0018_ops_admin_access
Revises: 0017_publication_dry_runs
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_ops_admin_access"
down_revision: str | None = "0017_publication_dry_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column(
            "is_ops_admin",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "is_ops_admin")
