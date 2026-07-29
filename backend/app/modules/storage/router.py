from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping, Sequence
from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.modules.accounts.router import ApiError, get_database_session
from app.modules.audit.service import AuditService
from app.modules.storage.repository import UploadBatchRepository
from app.modules.storage.s3 import StorageUnavailable
from app.modules.storage.schemas import (
    ConfirmUploadBatchRequest,
    CreateUploadBatchRequest,
    CreateUploadBatchResponse,
    RefreshUploadBatchRequest,
)
from app.modules.storage.service import (
    UploadBatchNotFound,
    UploadBatchService,
    UploadItemNotFound,
    UploadLifecycleUnavailable,
)
from app.modules.tenancy.dependencies import (
    require_tenant_capability,
    require_tenant_context,
)
from app.modules.tenancy.service import TenantContext


storage_router = APIRouter()


@dataclass(frozen=True, slots=True)
class _ErrorSpec:
    status_code: int
    message: str


_ERROR_SPECS = {
    "UPLOAD_BATCH_LIMIT_EXCEEDED": _ErrorSpec(422, "上传批次文件数量超过限制"),
    "UPLOAD_PENDING_QUOTA_EXCEEDED": _ErrorSpec(409, "当前账号待确认上传容量不足"),
    "UPLOAD_FILE_TYPE_REJECTED": _ErrorSpec(422, "上传文件类型不受支持"),
    "UPLOAD_SIZE_EXCEEDED": _ErrorSpec(422, "上传文件或批次大小超过限制"),
    "UPLOAD_CHECKSUM_MISMATCH": _ErrorSpec(422, "上传文件摘要校验失败"),
    "UPLOAD_OBJECT_CONFLICT": _ErrorSpec(409, "上传对象与已有内容冲突"),
    "UPLOAD_URL_EXPIRED": _ErrorSpec(409, "上传地址已过期"),
    "UPLOAD_BATCH_INCOMPLETE": _ErrorSpec(409, "上传批次尚未完成"),
    "UPLOAD_INVALID_STATE": _ErrorSpec(409, "当前上传状态不允许该操作"),
    "IDEMPOTENCY_KEY_REUSED": _ErrorSpec(409, "幂等键已用于不同请求"),
    "STORAGE_TEMPORARILY_UNAVAILABLE": _ErrorSpec(503, "对象存储服务暂时不可用"),
}


def domain_api_error(code: str) -> ApiError:
    spec = _ERROR_SPECS[code]
    return ApiError(status_code=spec.status_code, code=code, message=spec.message)


def _domain_error_response(code: str) -> JSONResponse:
    error = domain_api_error(code)
    return JSONResponse(
        status_code=error.status_code,
        content={"code": error.code, "message": error.message},
    )


def storage_validation_api_error(
    errors: Sequence[Mapping[str, object]],
) -> ApiError:
    for error in errors:
        raw_location = error.get("loc")
        location: tuple[object, ...] = (
            tuple(raw_location) if isinstance(raw_location, (list, tuple)) else ()
        )
        if location[-2:] == ("body", "items") and error.get("type") == "too_long":
            return domain_api_error("UPLOAD_BATCH_LIMIT_EXCEEDED")
        field_name = location[-1] if location else None
        if field_name == "content_type":
            return domain_api_error("UPLOAD_FILE_TYPE_REJECTED")
        if field_name == "byte_size":
            return domain_api_error("UPLOAD_SIZE_EXCEEDED")
        if field_name == "sha256":
            return domain_api_error("UPLOAD_CHECKSUM_MISMATCH")
        message = error.get("msg")
        if isinstance(message, str) and "batch byte size exceeds" in message:
            return domain_api_error("UPLOAD_SIZE_EXCEEDED")
    return ApiError(
        status_code=422,
        code="REQUEST_VALIDATION_FAILED",
        message="请求参数无效",
    )


def get_upload_batch_service(
    request: Request,
    session: Annotated[Session, Depends(get_database_session)],
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> UploadBatchService:
    return UploadBatchService(
        session=session,
        repository=UploadBatchRepository(session),
        storage=request.app.state.container.object_storage,
        audit_service=AuditService(),
        organization_id=context.organization_id,
        presign_seconds=request.app.state.container.settings.s3_presign_seconds,
    )


def _raise_domain_api_error(error: Exception) -> NoReturn:
    if isinstance(error, UploadBatchNotFound):
        raise ApiError(
            status_code=404,
            code="UPLOAD_BATCH_NOT_FOUND",
            message="上传批次不存在",
        ) from error
    if isinstance(error, UploadItemNotFound):
        raise ApiError(
            status_code=404,
            code="UPLOAD_ITEM_NOT_FOUND",
            message="上传项目不存在",
        ) from error
    if isinstance(error, (StorageUnavailable, UploadLifecycleUnavailable)):
        raise domain_api_error("STORAGE_TEMPORARILY_UNAVAILABLE") from error
    code = getattr(error, "code", None)
    if isinstance(code, str) and code in _ERROR_SPECS:
        raise domain_api_error(code) from error
    raise error


@storage_router.post(
    "/upload-batches",
    status_code=status.HTTP_201_CREATED,
    response_model=CreateUploadBatchResponse,
    response_model_exclude_none=True,
)
def create_upload_batch(
    payload: CreateUploadBatchRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    service: Annotated[UploadBatchService, Depends(get_upload_batch_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ],
) -> CreateUploadBatchResponse:
    try:
        return service.create(
            account_id=context.account_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
            request=payload,
        )
    except Exception as error:
        _raise_domain_api_error(error)


@storage_router.get(
    "/upload-batches/{batch_id}",
    response_model=CreateUploadBatchResponse,
    response_model_exclude_none=True,
)
def get_upload_batch(
    batch_id: UUID,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    service: Annotated[UploadBatchService, Depends(get_upload_batch_service)],
) -> CreateUploadBatchResponse:
    try:
        return service.get_batch(account_id=context.account_id, batch_id=batch_id)
    except Exception as error:
        _raise_domain_api_error(error)


@storage_router.post(
    "/upload-batches/{batch_id}/refresh",
    response_model=CreateUploadBatchResponse,
    response_model_exclude_none=True,
)
def refresh_upload_batch(
    batch_id: UUID,
    payload: RefreshUploadBatchRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    service: Annotated[UploadBatchService, Depends(get_upload_batch_service)],
) -> CreateUploadBatchResponse:
    try:
        return service.refresh(
            account_id=context.account_id,
            batch_id=batch_id,
            client_ids=payload.client_ids,
            request_id=request.state.request_id,
        )
    except Exception as error:
        _raise_domain_api_error(error)


@storage_router.post(
    "/upload-batches/{batch_id}/confirm",
    response_model=CreateUploadBatchResponse,
    response_model_exclude_none=True,
)
def confirm_upload_batch(
    batch_id: UUID,
    payload: ConfirmUploadBatchRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:confirm"))
    ],
    service: Annotated[UploadBatchService, Depends(get_upload_batch_service)],
) -> CreateUploadBatchResponse | JSONResponse:
    try:
        response = service.confirm(
            account_id=context.account_id,
            batch_id=batch_id,
            client_ids=payload.client_ids,
            request_id=request.state.request_id,
        )
        if any(item.failure_code == "UPLOAD_OBJECT_CONFLICT" for item in response.items):
            return _domain_error_response("UPLOAD_OBJECT_CONFLICT")
        if any(item.result == "storage_unavailable" for item in response.items):
            raise domain_api_error("STORAGE_TEMPORARILY_UNAVAILABLE")
        return response
    except Exception as error:
        _raise_domain_api_error(error)
