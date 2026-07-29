from __future__ import annotations

from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.pagination import InvalidPageCursor
from app.modules.accounts.router import ApiError, get_database_session
from app.modules.audit.service import AuditService
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.repository import ImportRepository
from app.modules.imports.schemas import (
    CreateImportRequest,
    ImportJobListPage,
    ImportJobView,
)
from app.modules.imports.service import (
    IdempotencyKeyReused,
    ImportAccountScopeMismatch,
    ImportAssetMismatch,
    ImportContractInvalid,
    ImportNotFound,
    ImportNotConfirmable,
    ImportSecretFieldDetected,
    ImportService,
    ImportServiceError,
    UploadBatchIncomplete,
)
from app.modules.storage.repository import UploadBatchRepository
from app.modules.tenancy.dependencies import (
    require_tenant_capability,
    require_tenant_context,
)
from app.modules.tenancy.service import TenantContext


imports_router = APIRouter()


def get_import_service(
    session: Annotated[Session, Depends(get_database_session)],
    _context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> ImportService:
    return ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
    )


def _raise_api_error(error: Exception) -> NoReturn:
    if isinstance(error, InvalidPageCursor):
        raise ApiError(
            status_code=422,
            code="INVALID_PAGE_CURSOR",
            message="分页游标无效",
        ) from error
    if isinstance(error, IdempotencyKeyReused):
        raise ApiError(
            status_code=409,
            code=error.code,
            message="幂等键已用于不同请求",
        ) from error
    if isinstance(error, ImportNotFound):
        raise ApiError(status_code=404, code=error.code, message="导入任务不存在") from error
    if isinstance(error, ImportNotConfirmable):
        raise ApiError(status_code=409, code=error.code, message="导入任务当前不可确认") from error
    if isinstance(error, ImportSecretFieldDetected):
        raise ApiError(
            status_code=422,
            code=error.code,
            message="导入清单包含不允许的敏感字段",
        ) from error
    if isinstance(error, ImportContractInvalid):
        raise ApiError(status_code=422, code=error.code, message="导入清单不符合契约") from error
    if isinstance(error, UploadBatchIncomplete):
        raise ApiError(status_code=409, code=error.code, message="上传批次尚未确认") from error
    if isinstance(error, (ImportAccountScopeMismatch, ImportAssetMismatch)):
        raise ApiError(status_code=409, code=error.code, message="导入范围校验失败") from error
    if isinstance(error, ImportServiceError):
        raise ApiError(status_code=422, code=error.code, message="导入请求无效") from error
    raise error


@imports_router.post(
    "",
    response_model=ImportJobView,
    response_model_exclude_none=True,
)
def create_import(
    payload: CreateImportRequest,
    request: Request,
    response: Response,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    service: Annotated[ImportService, Depends(get_import_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ],
) -> ImportJobView:
    try:
        result, created = service.create(
            account_id=context.account_id,
            actor_id=context.account_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
            upload_batch_id=payload.upload_batch_id,
            manifest=payload.manifest,
        )
        response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return result
    except Exception as error:
        _raise_api_error(error)


@imports_router.get("", response_model=ImportJobListPage)
def list_imports(
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    service: Annotated[ImportService, Depends(get_import_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
    status_filter: Annotated[
        ImportJobStatus | None, Query(alias="status")
    ] = None,
) -> ImportJobListPage:
    try:
        return service.list_page(
            account_id=context.account_id,
            limit=limit,
            cursor=cursor,
            status=status_filter,
        )
    except Exception as error:
        _raise_api_error(error)


@imports_router.get("/{job_id}", response_model=ImportJobView, response_model_exclude_none=True)
def get_import(
    job_id: UUID,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    service: Annotated[ImportService, Depends(get_import_service)],
) -> ImportJobView:
    try:
        return service.get(account_id=context.account_id, job_id=job_id)
    except Exception as error:
        _raise_api_error(error)


@imports_router.post(
    "/{job_id}/confirm",
    response_model=ImportJobView,
    response_model_exclude_none=True,
    status_code=status.HTTP_202_ACCEPTED,
)
def confirm_import(
    job_id: UUID,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:confirm"))
    ],
    service: Annotated[ImportService, Depends(get_import_service)],
    confirmation_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ],
) -> ImportJobView:
    try:
        return service.confirm(
            account_id=context.account_id,
            actor_id=context.account_id,
            job_id=job_id,
            confirmation_key=confirmation_key,
            request_id=request.state.request_id,
        )
    except Exception as error:
        _raise_api_error(error)
