from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def enum_column(enum_class: type[StrEnum]) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda values: [item.value for item in values],
    )


class OrganizationStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class MembershipStatus(StrEnum):
    ACTIVE = "active"
    FROZEN = "frozen"


class OrganizationRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    OPERATOR = "operator"
    REVIEWER = "reviewer"
    PUBLISHER = "publisher"
    VIEWER = "viewer"


ORGANIZATION_ROLE_CAPABILITIES: dict[OrganizationRole, frozenset[str]] = {
    OrganizationRole.OWNER: frozenset(
        {
            "organization:manage",
            "member:manage",
            "audit:read",
            "import:create",
            "import:confirm",
            "product:read",
            "sku:configure",
            "content:edit",
            "content:approve",
            "version:freeze",
            "export:create",
            "ozon:publish_confirm",
        }
    ),
    OrganizationRole.ADMIN: frozenset(
        {
            "member:manage",
            "audit:read",
            "import:create",
            "import:confirm",
            "product:read",
            "sku:configure",
            "content:edit",
            "content:approve",
            "version:freeze",
            "export:create",
        }
    ),
    OrganizationRole.OPERATOR: frozenset(
        {
            "audit:read",
            "import:create",
            "import:confirm",
            "product:read",
            "sku:configure",
        }
    ),
    OrganizationRole.REVIEWER: frozenset(
        {"audit:read", "product:read", "content:edit", "content:approve", "version:freeze"}
    ),
    OrganizationRole.PUBLISHER: frozenset(
        {"audit:read", "product:read", "export:create", "ozon:publish_confirm"}
    ),
    OrganizationRole.VIEWER: frozenset({"audit:read", "product:read"}),
}


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    status: Mapped[OrganizationStatus] = mapped_column(
        enum_column(OrganizationStatus),
        nullable=False,
        default=OrganizationStatus.ACTIVE,
    )
    is_internal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    memberships: Mapped[list[OrganizationMembership]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )
    business_spaces: Mapped[list[BusinessSpace]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role: Mapped[OrganizationRole] = mapped_column(
        enum_column(OrganizationRole), nullable=False
    )
    status: Mapped[MembershipStatus] = mapped_column(
        enum_column(MembershipStatus),
        nullable=False,
        default=MembershipStatus.ACTIVE,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    organization: Mapped[Organization] = relationship(back_populates="memberships")
    account: Mapped["Account"] = relationship(back_populates="organization_memberships")

    @property
    def capabilities(self) -> frozenset[str]:
        return ORGANIZATION_ROLE_CAPABILITIES[self.role]


class BusinessSpace(Base):
    __tablename__ = "business_spaces"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_business_spaces_org_slug"),
        UniqueConstraint("id", "organization_id", name="uq_business_spaces_id_org"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False, default="OZON")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    organization: Mapped[Organization] = relationship(back_populates="business_spaces")


class PlatformConnectionStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    DISABLED = "disabled"


class PlatformConnection(Base):
    __tablename__ = "platform_connections"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "business_space_id", "platform_code", "display_name",
            name="uq_platform_connections_scope_name",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    business_space_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("business_spaces.id", ondelete="CASCADE"), nullable=False
    )
    platform_code: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[PlatformConnectionStatus] = mapped_column(
        enum_column(PlatformConnectionStatus),
        nullable=False,
        default=PlatformConnectionStatus.DRAFT,
    )


class Store(Base):
    __tablename__ = "stores"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "business_space_id",
            name="uq_stores_id_org_space",
        ),
        UniqueConstraint(
            "organization_id", "platform_connection_id", "display_name",
            name="uq_stores_connection_name",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    business_space_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("business_spaces.id", ondelete="CASCADE"), nullable=False
    )
    platform_connection_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("platform_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class OrganizationInvitation(Base):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        UniqueConstraint("organization_id", "token_digest", name="uq_invitation_org_digest"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[OrganizationRole] = mapped_column(
        enum_column(OrganizationRole), nullable=False
    )
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


from app.modules.accounts.models import Account  # noqa: E402
