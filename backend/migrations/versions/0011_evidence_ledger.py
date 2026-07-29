"""建立商品事实证据、裁决与冻结事实包。

Revision ID: 0011_evidence_ledger
Revises: 0010_billing_resource_contracts
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0011_evidence_ledger"
down_revision: str | None = "0010_billing_resource_contracts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_facts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("sku_id", sa.Uuid(), nullable=True),
        sa.Column("fact_key", sa.String(length=120), nullable=False),
        sa.Column("value_text", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("scope", sa.String(length=7), nullable=False),
        sa.Column("source_kind", sa.String(length=40), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("high_risk", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(length=9), nullable=False),
        sa.Column("row_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(scope = 'PRODUCT' AND sku_id IS NULL) OR "
            "(scope = 'SKU' AND sku_id IS NOT NULL)",
            name="ck_product_facts_scope",
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_product_facts_confidence",
        ),
        sa.CheckConstraint("row_version >= 1", name="ck_product_facts_row_version"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_product_facts_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_product_facts_account_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id", "sku_id"],
            ["skus.account_id", "skus.source_product_id", "skus.id"],
            name="fk_product_facts_account_product_sku",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_product_facts"),
        sa.UniqueConstraint("account_id", "id", name="uq_product_facts_account_id"),
    )
    op.create_index(
        "ix_product_facts_product_group",
        "product_facts",
        ["account_id", "source_product_id", "fact_key", "sku_id"],
    )
    op.create_table(
        "fact_create_commands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_digest", sa.String(length=64), nullable=False),
        sa.Column("fact_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "fact_id"],
            ["product_facts.account_id", "product_facts.id"],
            name="fk_fact_commands_account_fact",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fact_create_commands"),
        sa.UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_fact_commands_account_idempotency",
        ),
    )
    op.create_table(
        "fact_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("fact_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=7), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("before_version", sa.Integer(), nullable=False),
        sa.Column("after_version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_fact_decisions_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "fact_id"],
            ["product_facts.account_id", "product_facts.id"],
            name="fk_fact_decisions_account_fact",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fact_decisions"),
    )
    op.create_index(
        "ix_fact_decisions_fact_created",
        "fact_decisions",
        ["fact_id", "created_at"],
    )
    op.create_table(
        "fact_packages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("source_product_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("created_by_account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_fact_packages_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_fact_packages_account_product",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_fact_packages"),
        sa.UniqueConstraint(
            "account_id", "source_product_id", "version",
            name="uq_fact_packages_product_version",
        ),
        sa.UniqueConstraint(
            "account_id", "idempotency_key",
            name="uq_fact_packages_account_idempotency",
        ),
    )
    op.create_index(
        "ix_fact_packages_product_created",
        "fact_packages",
        ["source_product_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_fact_packages_product_created", table_name="fact_packages")
    op.drop_table("fact_packages")
    op.drop_index("ix_fact_decisions_fact_created", table_name="fact_decisions")
    op.drop_table("fact_decisions")
    op.drop_table("fact_create_commands")
    op.drop_index("ix_product_facts_product_group", table_name="product_facts")
    op.drop_table("product_facts")
