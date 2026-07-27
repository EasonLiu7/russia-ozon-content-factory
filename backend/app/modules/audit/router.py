from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.pagination import InvalidPageCursor
from app.core.security import AuthenticatedPrincipal
from app.modules.accounts.router import ApiError, get_database_session, require_capability
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditEntityType, AuditEventPage
from app.modules.audit.service import AuditReadService


audit_router = APIRouter()


def get_audit_read_service(
    session: Annotated[Session, Depends(get_database_session)],
) -> AuditReadService:
    return AuditReadService(repository=AuditRepository(session))


@audit_router.get("", response_model=AuditEventPage)
def list_audit_events(
    principal: Annotated[
        AuthenticatedPrincipal, Depends(require_capability("audit:read"))
    ],
    service: Annotated[AuditReadService, Depends(get_audit_read_service)],
    entity_type: Annotated[AuditEntityType, Query()],
    entity_id: Annotated[UUID, Query()],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
) -> AuditEventPage:
    try:
        return service.list_page(
            actor_id=principal.account_id,
            entity_type=entity_type,
            entity_id=entity_id,
            limit=limit,
            cursor=cursor,
        )
    except InvalidPageCursor as error:
        raise ApiError(
            status_code=422,
            code="INVALID_PAGE_CURSOR",
            message="分页游标无效",
        ) from error
