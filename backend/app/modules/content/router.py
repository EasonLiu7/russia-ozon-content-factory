from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app.modules.accounts.router import ApiError
from app.modules.audit.service import AuditService
from app.modules.content.schemas import ContentDraftResponse, GenerateDraftRequest
from app.modules.content.service import ContentError, ContentService
from app.modules.tenancy.dependencies import require_tenant_capability, require_tenant_context
from app.modules.tenancy.service import TenantContext

content_router = APIRouter()


def get_content_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> ContentService:
    return ContentService(
        request.app.state.container.session_factory, AuditService(), context.organization_id
    )


def _raise(error: ContentError) -> NoReturn:
    if error.code == "CONTENT_FACT_PACKAGE_NOT_FOUND":
        raise ApiError(status_code=404, code=error.code, message="冻结事实包不存在") from error
    if error.code == "CONTENT_IDEMPOTENCY_REUSED":
        raise ApiError(status_code=409, code=error.code, message="幂等请求已用于其他内容任务") from error
    raise ApiError(status_code=422, code=error.code, message="内容任务不符合业务规则") from error


@content_router.get("/products/{product_id}/content-drafts", response_model=list[ContentDraftResponse])
def list_drafts(
    product_id: UUID,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ContentService, Depends(get_content_service)],
) -> list[ContentDraftResponse]:
    return [ContentDraftResponse.from_view(value) for value in service.list(context.account_id, product_id)]


@content_router.post("/products/{product_id}/content-drafts", response_model=ContentDraftResponse, status_code=201)
def generate_draft(
    product_id: UUID,
    payload: GenerateDraftRequest,
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("content:edit"))],
    service: Annotated[ContentService, Depends(get_content_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> ContentDraftResponse:
    try:
        view = service.generate(
            account_id=context.account_id,
            actor_id=context.account_id,
            product_id=product_id,
            fact_package_id=payload.fact_package_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
        )
    except ContentError as error:
        _raise(error)
    return ContentDraftResponse.from_view(view)

