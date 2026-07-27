"""允许发件箱累计记录 broker 发布尝试。

Revision ID: 0007_import_outbox_retry
Revises: 0006_import_jobs
"""

import sqlalchemy as sa
from alembic import op


revision = "0007_import_outbox_retry"
down_revision = "0006_import_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "import_dispatch_outbox",
        "attempt_count",
        existing_type=sa.Integer(),
        type_=sa.BigInteger(),
        existing_nullable=False,
        existing_server_default=sa.text("0"),
    )
    op.drop_constraint(
        "ck_import_dispatch_outbox_attempt_count",
        "import_dispatch_outbox",
        type_="check",
    )
    op.create_check_constraint(
        "ck_import_dispatch_outbox_attempt_count",
        "import_dispatch_outbox",
        "attempt_count >= 0",
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM import_dispatch_outbox
                WHERE attempt_count > 3
            ) THEN
                RAISE EXCEPTION USING
                    MESSAGE = 'IMPORT_OUTBOX_DOWNGRADE_ATTEMPTS_EXCEED_THREE';
            END IF;
        END;
        $$;
        """
    )
    op.drop_constraint(
        "ck_import_dispatch_outbox_attempt_count",
        "import_dispatch_outbox",
        type_="check",
    )
    op.alter_column(
        "import_dispatch_outbox",
        "attempt_count",
        existing_type=sa.BigInteger(),
        type_=sa.Integer(),
        existing_nullable=False,
        existing_server_default=sa.text("0"),
        postgresql_using="attempt_count::integer",
    )
    op.create_check_constraint(
        "ck_import_dispatch_outbox_attempt_count",
        "import_dispatch_outbox",
        "attempt_count >= 0 AND attempt_count <= 3",
    )
