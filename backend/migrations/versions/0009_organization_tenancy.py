"""建立组织型多租户并为历史业务数据补充组织归属。

Revision ID: 0009_organization_tenancy
Revises: 0008_sku_production_configs
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_organization_tenancy"
down_revision: str | None = "0008_sku_production_configs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INTERNAL_ORGANIZATION_ID = "00000000-0000-0000-0000-000000000101"
INTERNAL_BUSINESS_SPACE_ID = "00000000-0000-0000-0000-000000000102"

TENANT_TABLES = (
    "upload_batches",
    "upload_items",
    "source_products",
    "capture_snapshots",
    "capture_attempts",
    "assets",
    "skus",
    "snapshot_skus",
    "snapshot_sku_assets",
    "sku_identity_candidates",
    "catalog_corrections",
    "import_jobs",
    "import_job_transitions",
    "import_dispatch_outbox",
    "sku_production_configs",
    "production_config_commands",
)

TENANT_IDEMPOTENCY_CONSTRAINTS = (
    (
        "upload_batches",
        "uq_upload_batches_account_idempotency",
        "uq_upload_batches_org_account_idempotency",
    ),
    (
        "import_jobs",
        "uq_import_jobs_account_idempotency",
        "uq_import_jobs_org_account_idempotency",
    ),
    (
        "production_config_commands",
        "uq_production_config_commands_account_key",
        "uq_production_config_commands_org_account_key",
    ),
)


def _enum_check(column: str, values: tuple[str, ...], name: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        f"{column} IN ({', '.join(repr(value) for value in values)})",
        name=name,
    )


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=9), server_default="active", nullable=False),
        sa.Column("is_internal", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        _enum_check(
            "status", ("active", "suspended"), "ck_organizations_organizationstatus"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organizations"),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_table(
        "organization_memberships",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=9), nullable=False),
        sa.Column("status", sa.String(length=6), server_default="active", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        _enum_check(
            "role",
            ("owner", "admin", "operator", "reviewer", "publisher", "viewer"),
            "ck_organization_memberships_organizationrole",
        ),
        _enum_check(
            "status",
            ("active", "frozen"),
            "ck_organization_memberships_membershipstatus",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_org_memberships_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name="fk_org_memberships_account",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "organization_id", "account_id", name="pk_organization_memberships"
        ),
    )
    op.create_table(
        "business_spaces",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("platform_code", sa.String(length=40), server_default="OZON", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_business_spaces_organization",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_business_spaces"),
        sa.UniqueConstraint(
            "organization_id", "slug", name="uq_business_spaces_org_slug"
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_business_spaces_id_org"),
    )
    op.create_table(
        "platform_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("platform_code", sa.String(length=40), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=8), server_default="draft", nullable=False),
        _enum_check(
            "status",
            ("draft", "active", "disabled"),
            "ck_platform_connections_platformconnectionstatus",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_platform_connections_organization",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["business_space_id"],
            ["business_spaces.id"],
            name="fk_platform_connections_business_space",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_platform_connections"),
        sa.UniqueConstraint(
            "organization_id",
            "business_space_id",
            "platform_code",
            "display_name",
            name="uq_platform_connections_scope_name",
        ),
    )
    op.create_table(
        "stores",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("business_space_id", sa.Uuid(), nullable=False),
        sa.Column("platform_connection_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_stores_organization", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["business_space_id"], ["business_spaces.id"],
            name="fk_stores_business_space", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["platform_connection_id"], ["platform_connections.id"],
            name="fk_stores_platform_connection", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_stores"),
        sa.UniqueConstraint(
            "organization_id", "platform_connection_id", "display_name",
            name="uq_stores_connection_name",
        ),
    )
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email_normalized", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=9), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        _enum_check(
            "role",
            ("owner", "admin", "operator", "reviewer", "publisher", "viewer"),
            "ck_organization_invitations_organizationrole",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"],
            name="fk_organization_invitations_organization", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_organization_invitations"),
        sa.UniqueConstraint(
            "organization_id", "token_digest", name="uq_invitation_org_digest"
        ),
    )

    op.execute(
        sa.text(
            "INSERT INTO organizations (id, name, slug, status, is_internal) "
            "VALUES (:id, '光序内部组织', 'guangxu-internal', 'active', true)"
        ).bindparams(
            sa.bindparam(
                "id",
                value=INTERNAL_ORGANIZATION_ID,
                type_=sa.Uuid(),
            )
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO business_spaces "
            "(id, organization_id, name, slug, platform_code, is_active) "
            "VALUES (:space_id, :organization_id, '俄罗斯 / Ozon', 'ru-ozon', 'OZON', true)"
        ).bindparams(
            sa.bindparam(
                "space_id",
                value=INTERNAL_BUSINESS_SPACE_ID,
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
            "INSERT INTO organization_memberships "
            "(organization_id, account_id, role, status) "
            "SELECT :organization_id, id, 'owner', 'active' FROM accounts"
        ).bindparams(
            sa.bindparam(
                "organization_id",
                value=INTERNAL_ORGANIZATION_ID,
                type_=sa.Uuid(),
            )
        )
    )

    for table_name in TENANT_TABLES:
        op.add_column(
            table_name,
            sa.Column(
                "organization_id",
                sa.Uuid(),
                server_default=sa.text(f"'{INTERNAL_ORGANIZATION_ID}'"),
                nullable=False,
            ),
        )
        op.create_foreign_key(
            f"fk_{table_name}_organization",
            table_name,
            "organizations",
            ["organization_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_index(
            f"ix_{table_name}_organization_id",
            table_name,
            ["organization_id"],
            unique=False,
        )
        op.alter_column(table_name, "organization_id", server_default=None)

    for table_name, old_name, new_name in TENANT_IDEMPOTENCY_CONSTRAINTS:
        op.drop_constraint(old_name, table_name, type_="unique")
        op.create_unique_constraint(
            new_name,
            table_name,
            ["organization_id", "account_id", "idempotency_key"],
        )

    op.add_column(
        "audit_events", sa.Column("organization_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        "fk_audit_events_organization",
        "audit_events",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_audit_events_organization_id",
        "audit_events",
        ["organization_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_audit_events_organization_id", table_name="audit_events")
    op.drop_constraint(
        "fk_audit_events_organization", "audit_events", type_="foreignkey"
    )
    op.drop_column("audit_events", "organization_id")
    for table_name, old_name, new_name in reversed(TENANT_IDEMPOTENCY_CONSTRAINTS):
        op.drop_constraint(new_name, table_name, type_="unique")
        op.create_unique_constraint(
            old_name,
            table_name,
            ["account_id", "idempotency_key"],
        )
    for table_name in reversed(TENANT_TABLES):
        op.drop_index(f"ix_{table_name}_organization_id", table_name=table_name)
        op.drop_constraint(
            f"fk_{table_name}_organization", table_name, type_="foreignkey"
        )
        op.drop_column(table_name, "organization_id")
    op.drop_table("organization_invitations")
    op.drop_table("stores")
    op.drop_table("platform_connections")
    op.drop_table("business_spaces")
    op.drop_table("organization_memberships")
    op.drop_table("organizations")
