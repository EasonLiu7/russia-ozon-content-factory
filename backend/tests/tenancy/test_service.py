from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.models import Account
from app.modules.tenancy.models import (
    BusinessSpace,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.tenancy.repository import TenancyRepository
from app.modules.tenancy.service import (
    TenantContext,
    TenantResourceNotFound,
    TenancyService,
)


def principal(account_id) -> AuthenticatedPrincipal:
    return AuthenticatedPrincipal(
        account_id=account_id,
        email_normalized="member@example.test",
        roles=frozenset(),
        capabilities=frozenset({"forged:capability"}),
    )


def setup_membership(
    session: Session, *, role: OrganizationRole = OrganizationRole.OPERATOR
):
    member = Account(email_normalized="member@example.test", password_hash="test-only")
    organization = Organization(name="光序测试组织", slug="guangxu-test")
    space = BusinessSpace(organization=organization, name="俄罗斯 / Ozon", slug="ru-ozon")
    membership = OrganizationMembership(
        account=member, organization=organization, role=role
    )
    session.add_all([member, organization, space, membership])
    session.flush()
    return member, organization, space, membership


def test_resolve_context_uses_database_membership_capabilities(
    session: Session,
) -> None:
    member, organization, space, _membership = setup_membership(session)
    service = TenancyService(TenancyRepository(session))

    context = service.resolve_context(
        principal=principal(member.id),
        organization_id=organization.id,
        business_space_id=space.id,
    )

    assert context == TenantContext(
        account_id=member.id,
        organization_id=organization.id,
        business_space_id=space.id,
        capabilities=frozenset(
            {
                "audit:read",
                "import:create",
                "import:confirm",
                "product:read",
                "sku:configure",
            }
        ),
    )
    assert "forged:capability" not in context.capabilities


def test_non_member_frozen_member_and_cross_organization_space_are_hidden(
    session: Session,
) -> None:
    member, organization, space, membership = setup_membership(session)
    other = Organization(name="其他组织", slug="other")
    other_space = BusinessSpace(organization=other, name="其他空间", slug="other")
    session.add_all([other, other_space])
    session.flush()
    service = TenancyService(TenancyRepository(session))

    for account_id, organization_id, business_space_id in (
        (uuid4(), organization.id, space.id),
        (member.id, organization.id, other_space.id),
    ):
        with pytest.raises(TenantResourceNotFound):
            service.resolve_context(
                principal=principal(account_id),
                organization_id=organization_id,
                business_space_id=business_space_id,
            )

    membership.status = MembershipStatus.FROZEN
    session.flush()
    with pytest.raises(TenantResourceNotFound):
        service.resolve_context(
            principal=principal(member.id),
            organization_id=organization.id,
            business_space_id=space.id,
        )

