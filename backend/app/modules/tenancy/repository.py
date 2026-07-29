from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.modules.tenancy.models import (
    BusinessSpace,
    Organization,
    OrganizationMembership,
)
from app.modules.tenancy.session_scope import activate_tenant_session


class TenancyRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def membership(
        self, *, account_id: UUID, organization_id: UUID
    ) -> OrganizationMembership | None:
        statement = (
            select(OrganizationMembership)
            .options(joinedload(OrganizationMembership.organization))
            .where(
                OrganizationMembership.account_id == account_id,
                OrganizationMembership.organization_id == organization_id,
            )
        )
        return self._session.scalar(statement)

    def business_space(
        self, *, organization_id: UUID, business_space_id: UUID
    ) -> BusinessSpace | None:
        return self._session.scalar(
            select(BusinessSpace).where(
                BusinessSpace.id == business_space_id,
                BusinessSpace.organization_id == organization_id,
            )
        )

    def organizations_for_account(
        self, account_id: UUID
    ) -> list[OrganizationMembership]:
        return list(
            self._session.scalars(
                select(OrganizationMembership)
                .options(joinedload(OrganizationMembership.organization))
                .where(OrganizationMembership.account_id == account_id)
                .order_by(OrganizationMembership.created_at, OrganizationMembership.organization_id)
            )
        )

    def add_organization(self, organization: Organization) -> None:
        self._session.add(organization)
        self._session.flush()

    def activate(self, organization_id: UUID) -> None:
        activate_tenant_session(self._session, organization_id)
