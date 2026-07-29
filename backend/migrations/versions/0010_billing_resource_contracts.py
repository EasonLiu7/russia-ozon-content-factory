"""建立软件会员、AI 资源与存储资源三套独立非生产账本。

Revision ID: 0010_billing_resource_contracts
Revises: 0009_organization_tenancy
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_billing_resource_contracts"
down_revision: str | None = "0009_organization_tenancy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INTERNAL_ORGANIZATION_ID = "00000000-0000-0000-0000-000000000101"
INTERNAL_SUBSCRIPTION_ID = "00000000-0000-0000-0000-000000000110"
INTERNAL_WALLET_ID = "00000000-0000-0000-0000-000000000111"


def upgrade() -> None:
    op.create_table(
        "organization_subscriptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("plan_code", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("price_version", sa.String(length=80), nullable=False),
        sa.Column("amount_microunits", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("current_period_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_period_ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('trial', 'active', 'renewal_due', 'grace_period', "
            "'read_only', 'terminated')",
            name="ck_organization_subscriptions_subscriptionstatus",
        ),
        sa.CheckConstraint(
            "amount_microunits >= 0", name="ck_subscription_amount_nonnegative"
        ),
        sa.CheckConstraint(
            "length(price_version) > 0", name="ck_subscription_price_version"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_organization_subscriptions_organization",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organization_subscriptions"),
        sa.UniqueConstraint(
            "organization_id", name="uq_organization_subscriptions_org"
        ),
    )
    op.create_table(
        "ai_wallet_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_wallet_accounts_organization",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_wallet_accounts"),
        sa.UniqueConstraint("organization_id", name="uq_ai_wallet_accounts_org"),
    )
    op.create_table(
        "ai_ledger_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("wallet_account_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("amount_microunits", sa.BigInteger(), nullable=False),
        sa.Column("price_version", sa.String(length=80), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("reference_type", sa.String(length=80), nullable=False),
        sa.Column("reference_id", sa.String(length=160), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('reserve', 'settle', 'release', 'adjustment')",
            name="ck_ai_ledger_entries_ailedgerentrykind",
        ),
        sa.CheckConstraint("length(price_version) > 0", name="ck_ai_ledger_price_version"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_ledger_entries_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["wallet_account_id"],
            ["ai_wallet_accounts.id"],
            name="fk_ai_ledger_entries_wallet",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_ledger_entries"),
        sa.UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_ai_ledger_entries_org_idempotency",
        ),
    )
    op.create_index(
        "ix_ai_ledger_entries_org_created",
        "ai_ledger_entries",
        ["organization_id", "created_at"],
    )
    op.create_table(
        "storage_ledger_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=9), nullable=False),
        sa.Column("byte_seconds", sa.BigInteger(), nullable=False),
        sa.Column("price_version", sa.String(length=80), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("object_reference", sa.String(length=300), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "category IN ('original', 'generated', 'frozen', 'export')",
            name="ck_storage_ledger_entries_storagecategory",
        ),
        sa.CheckConstraint(
            "byte_seconds >= 0", name="ck_storage_ledger_byte_seconds"
        ),
        sa.CheckConstraint(
            "length(price_version) > 0", name="ck_storage_ledger_price_version"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_storage_ledger_entries_organization",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_storage_ledger_entries"),
        sa.UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_storage_ledger_entries_org_idempotency",
        ),
    )
    op.create_index(
        "ix_storage_ledger_entries_org_created",
        "storage_ledger_entries",
        ["organization_id", "created_at"],
    )
    op.execute(
        sa.text(
            "INSERT INTO organization_subscriptions "
            "(id, organization_id, plan_code, status, price_version, "
            "amount_microunits, currency, current_period_started_at, current_period_ends_at) "
            "VALUES (:id, :organization_id, 'internal-preview', 'active', "
            "'internal-preview-v1', 0, 'USD', "
            "'2026-07-01T00:00:00+00:00', '2099-12-31T23:59:59+00:00')"
        ).bindparams(
            sa.bindparam(
                "id",
                value=INTERNAL_SUBSCRIPTION_ID,
                type_=sa.Uuid(),
            ),
            sa.bindparam(
                "organization_id",
                value=INTERNAL_ORGANIZATION_ID,
                type_=sa.Uuid(),
            ),
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO ai_wallet_accounts (id, organization_id, currency) "
            "VALUES (:id, :organization_id, 'USD')"
        ).bindparams(
            sa.bindparam(
                "id",
                value=INTERNAL_WALLET_ID,
                type_=sa.Uuid(),
            ),
            sa.bindparam(
                "organization_id",
                value=INTERNAL_ORGANIZATION_ID,
                type_=sa.Uuid(),
            ),
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_storage_ledger_entries_org_created",
        table_name="storage_ledger_entries",
    )
    op.drop_table("storage_ledger_entries")
    op.drop_index("ix_ai_ledger_entries_org_created", table_name="ai_ledger_entries")
    op.drop_table("ai_ledger_entries")
    op.drop_table("ai_wallet_accounts")
    op.drop_table("organization_subscriptions")
