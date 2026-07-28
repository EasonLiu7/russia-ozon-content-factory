from __future__ import annotations

from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from app.modules.accounts.router import ApiError
from app.modules.audit.service import AuditService
from app.modules.production.enums import ProductionErrorCode
from app.modules.production.rules import ProductionTarget
from app.modules.production.schemas import (
    BatchConfigureRequest,
    BatchConfigureResponse,
    ConfigureProductionRequest,
    ProductSkuListResponse,
    ProductionConfigResponse,
)
from app.modules.production.service import (
    BatchConfigureCommand,
    BatchConfigureItemCommand,
    ConfigureCommand,
    ProductionConfigService,
    ProductionServiceError,
)
from app.modules.tenancy.dependencies import (
    require_tenant_capability,
    require_tenant_context,
)
from app.modules.tenancy.service import TenantContext


production_router = APIRouter()

_CONFLICT_CODES = {
    ProductionErrorCode.VERSION_CONFLICT.value,
    ProductionErrorCode.IDEMPOTENCY_KEY_REUSED.value,
}


def get_production_config_service(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_context)],
) -> ProductionConfigService:
    return ProductionConfigService(
        session_factory=request.app.state.container.session_factory,
        audit_service=AuditService(),
        organization_id=context.organization_id,
    )


def _raise_production_api_error(error: ProductionServiceError) -> NoReturn:
    if error.code == ProductionErrorCode.NOT_FOUND.value:
        raise ApiError(status_code=404, code=error.code, message="SKU 不存在") from error
    if error.code in _CONFLICT_CODES:
        raise ApiError(status_code=409, code=error.code, message="SKU 制作配置发生冲突") from error
    if error.code in {item.value for item in ProductionErrorCode}:
        raise ApiError(status_code=422, code=error.code, message="SKU 制作配置不符合规则") from error
    raise error


def _conflict_response(error: ProductionServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "code": error.code,
            "message": "SKU 制作配置版本已变化",
            "current_version": error.current_version,
        },
    )


@production_router.get(
    "/products/{product_id}/skus",
    response_model=ProductSkuListResponse,
)
def get_product_skus(
    product_id: UUID,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("product:read"))
    ],
    service: Annotated[ProductionConfigService, Depends(get_production_config_service)],
) -> ProductSkuListResponse:
    view = service.get_product_skus(
        account_id=context.account_id,
        source_product_id=product_id,
    )
    if not view.skus:
        raise ApiError(status_code=404, code="PRODUCT_NOT_FOUND", message="商品不存在")
    return ProductSkuListResponse.from_view(view)


@production_router.patch(
    "/skus/{sku_id}/production-config",
    response_model=ProductionConfigResponse,
)
def configure_production(
    sku_id: UUID,
    payload: ConfigureProductionRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("sku:configure"))
    ],
    service: Annotated[ProductionConfigService, Depends(get_production_config_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]{1,128}$",
        ),
    ],
) -> ProductionConfigResponse | JSONResponse:
    try:
        result = service.configure_one(
            account_id=context.account_id,
            actor_id=context.account_id,
            sku_id=sku_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
            command=ConfigureCommand(
                expected_version=payload.expected_version,
                target=ProductionTarget(
                    status=payload.selection_status,
                    quantities=payload.quantities.to_domain(),
                    insufficient_reason=payload.insufficient_reason,
                ),
            ),
        )
    except ProductionServiceError as error:
        if error.code == ProductionErrorCode.VERSION_CONFLICT.value:
            return _conflict_response(error)
        _raise_production_api_error(error)
    return ProductionConfigResponse.from_result(result)


@production_router.post(
    "/skus/batch-production-config",
    response_model=BatchConfigureResponse,
)
def configure_production_batch(
    payload: BatchConfigureRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("sku:configure"))
    ],
    service: Annotated[ProductionConfigService, Depends(get_production_config_service)],
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]{1,128}$",
        ),
    ],
) -> BatchConfigureResponse:
    try:
        result = service.configure_batch(
            account_id=context.account_id,
            actor_id=context.account_id,
            idempotency_key=idempotency_key,
            request_id=request.state.request_id,
            command=BatchConfigureCommand(
                items=tuple(
                    BatchConfigureItemCommand(
                        sku_id=item.sku_id,
                        command=ConfigureCommand(
                            expected_version=item.expected_version,
                            target=ProductionTarget(
                                status=item.selection_status,
                                quantities=item.quantities.to_domain(),
                                insufficient_reason=item.insufficient_reason,
                            ),
                        ),
                    )
                    for item in payload.items
                )
            ),
        )
    except ProductionServiceError as error:
        _raise_production_api_error(error)
    return BatchConfigureResponse.from_result(result)
