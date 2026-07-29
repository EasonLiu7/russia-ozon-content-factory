from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.router import (
    ApiError,
    CapabilityDenied,
    get_current_principal,
    get_database_session,
)
from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.tenancy.repository import TenancyRepository
from app.modules.tenancy.service import (
    TenantContext,
    TenantResourceNotFound,
    TenancyService,
)


def get_tenancy_service(
    session: Annotated[Session, Depends(get_database_session)],
) -> TenancyService:
    return TenancyService(TenancyRepository(session))


def require_tenant_context(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    service: Annotated[TenancyService, Depends(get_tenancy_service)],
    x_organization_id: Annotated[str | None, Header()] = None,
    x_business_space_id: Annotated[str | None, Header()] = None,
) -> TenantContext:
    if x_organization_id is None or x_business_space_id is None:
        raise ApiError(
            status_code=400,
            code="TENANT_CONTEXT_REQUIRED",
            message="缺少组织或业务空间上下文",
        )
    try:
        organization_id = UUID(x_organization_id)
        business_space_id = UUID(x_business_space_id)
    except ValueError as error:
        raise ApiError(
            status_code=400,
            code="TENANT_CONTEXT_REQUIRED",
            message="组织上下文格式无效",
        ) from error
    try:
        return service.resolve_context(
            principal=principal,
            organization_id=organization_id,
            business_space_id=business_space_id,
        )
    except TenantResourceNotFound as error:
        raise ApiError(
            status_code=404,
            code="RESOURCE_NOT_FOUND",
            message="资源不存在",
        ) from error


def require_tenant_capability(
    capability: str,
) -> Callable[..., TenantContext]:
    def check(
        request: Request,
        context: Annotated[TenantContext, Depends(require_tenant_context)],
        session: Annotated[Session, Depends(get_database_session)],
    ) -> TenantContext:
        if capability not in context.capabilities:
            AuditService().append(
                session,
                AuditEventDraft(
                    actor_id=context.account_id,
                    action="authorization.capability_denied",
                    entity_type="capability",
                    entity_id=capability,
                    request_id=request.state.request_id,
                    before=None,
                    after=None,
                    context={"capability": capability},
                ),
            )
            session.flush()
            raise CapabilityDenied(
                status_code=403,
                code="CAPABILITY_REQUIRED",
                message="当前账号缺少所需能力",
            )
        return context

    return check
