from dataclasses import dataclass
from uuid import UUID

from app.core.security import AuthenticatedPrincipal
from app.modules.tenancy.models import MembershipStatus, OrganizationStatus
from app.modules.tenancy.repository import TenancyRepository


@dataclass(frozen=True, slots=True)
class TenantContext:
    account_id: UUID
    organization_id: UUID
    business_space_id: UUID
    capabilities: frozenset[str]


class TenantResourceNotFound(LookupError):
    pass


class TenancyService:
    def __init__(self, repository: TenancyRepository) -> None:
        self._repository = repository

    def resolve_context(
        self,
        *,
        principal: AuthenticatedPrincipal,
        organization_id: UUID,
        business_space_id: UUID,
    ) -> TenantContext:
        membership = self._repository.membership(
            account_id=principal.account_id, organization_id=organization_id
        )
        if (
            membership is None
            or membership.status is not MembershipStatus.ACTIVE
            or membership.organization.status is not OrganizationStatus.ACTIVE
        ):
            raise TenantResourceNotFound
        business_space = self._repository.business_space(
            organization_id=organization_id, business_space_id=business_space_id
        )
        if business_space is None or not business_space.is_active:
            raise TenantResourceNotFound
        self._repository.activate(organization_id)
        return TenantContext(
            account_id=principal.account_id,
            organization_id=organization_id,
            business_space_id=business_space_id,
            capabilities=membership.capabilities,
        )
