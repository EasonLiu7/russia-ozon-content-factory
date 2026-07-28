from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.router import get_current_principal, get_database_session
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
        raise HTTPException(
            status_code=400,
            detail={"code": "TENANT_CONTEXT_REQUIRED", "message": "缺少组织或业务空间上下文"},
        )
    try:
        organization_id = UUID(x_organization_id)
        business_space_id = UUID(x_business_space_id)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail={"code": "TENANT_CONTEXT_REQUIRED", "message": "组织上下文格式无效"},
        ) from error
    try:
        return service.resolve_context(
            principal=principal,
            organization_id=organization_id,
            business_space_id=business_space_id,
        )
    except TenantResourceNotFound as error:
        raise HTTPException(
            status_code=404,
            detail={"code": "RESOURCE_NOT_FOUND", "message": "资源不存在"},
        ) from error
