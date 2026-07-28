from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account
from app.modules.tenancy.models import (
    BusinessSpace,
    Organization,
    OrganizationMembership,
    OrganizationRole,
)


def account(email: str) -> Account:
    return Account(email_normalized=email, password_hash="test-only")


def test_one_account_can_belong_to_multiple_organizations(session: Session) -> None:
    member = account("member@example.test")
    first = Organization(name="第一组织", slug="first")
    second = Organization(name="第二组织", slug="second")
    session.add_all(
        [
            member,
            first,
            second,
            OrganizationMembership(
                account=member, organization=first, role=OrganizationRole.OWNER
            ),
            OrganizationMembership(
                account=member, organization=second, role=OrganizationRole.VIEWER
            ),
        ]
    )
    session.flush()

    assert {membership.organization.slug for membership in member.organization_memberships} == {
        "first",
        "second",
    }


def test_business_space_slug_is_unique_only_inside_its_organization(
    session: Session,
) -> None:
    first = Organization(name="第一组织", slug="first")
    second = Organization(name="第二组织", slug="second")
    session.add_all(
        [
            first,
            second,
            BusinessSpace(organization=first, name="俄罗斯", slug="ru-ozon"),
            BusinessSpace(organization=second, name="俄罗斯", slug="ru-ozon"),
        ]
    )
    session.flush()

    session.add(
        BusinessSpace(
            id=uuid4(), organization=first, name="重复空间", slug="ru-ozon"
        )
    )
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
    else:
        raise AssertionError("同一组织内不得重复业务空间 slug")

