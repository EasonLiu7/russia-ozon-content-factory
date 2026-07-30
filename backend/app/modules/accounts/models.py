from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String, Text, Uuid, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import AuthenticatedPrincipal, OrganizationAccess


class Role(StrEnum):
    OPERATOR = "operator"
    REVIEWER = "reviewer"
    PUBLISHER = "publisher"


ROLE_CAPABILITIES: dict[Role, frozenset[str]] = {
    Role.OPERATOR: frozenset(
        {
            "audit:read",
            "import:create",
            "import:confirm",
            "product:read",
            "sku:configure",
        }
    ),
    Role.REVIEWER: frozenset({"content:edit", "content:approve", "version:freeze"}),
    Role.PUBLISHER: frozenset({"export:create", "ozon:publish_confirm"}),
}


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    email_normalized: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_ops_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    roles: Mapped[list[AccountRole]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
    sessions: Mapped[list[AuthSession]] = relationship(back_populates="account")
    organization_memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )

    def can(self, capability: str) -> bool:
        if capability == "ops:access":
            return bool(self.is_ops_admin)
        return capability in frozenset().union(
            *(ROLE_CAPABILITIES[item.role] for item in self.roles)
        )

    def to_principal(self) -> AuthenticatedPrincipal:
        active_memberships = tuple(
            membership
            for membership in self.organization_memberships
            if membership.status.value == "active"
            and membership.organization.status.value == "active"
        )
        return AuthenticatedPrincipal(
            account_id=self.id,
            email_normalized=self.email_normalized,
            roles=frozenset(item.role.value for item in self.roles),
            capabilities=frozenset(
                {
                    capability
                    for item in self.roles
                    for capability in ROLE_CAPABILITIES[item.role]
                }
                | ({"ops:access"} if self.is_ops_admin else set())
            ),
            organizations=tuple(
                OrganizationAccess(
                    organization_id=membership.organization_id,
                    organization_name=membership.organization.name,
                    organization_slug=membership.organization.slug,
                    role=membership.role.value,
                    capabilities=membership.capabilities,
                    business_spaces=tuple(
                        (
                            space.id,
                            space.name,
                            space.slug,
                            space.platform_code,
                        )
                        for space in membership.organization.business_spaces
                        if space.is_active
                    ),
                )
                for membership in active_memberships
            ),
        )


class AccountRole(Base):
    __tablename__ = "account_roles"

    account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum_class: [item.value for item in enum_class],
        ),
        primary_key=True,
    )

    account: Mapped[Account] = relationship(back_populates="roles")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[Account] = relationship(back_populates="sessions")


from app.modules.tenancy.models import OrganizationMembership  # noqa: E402
