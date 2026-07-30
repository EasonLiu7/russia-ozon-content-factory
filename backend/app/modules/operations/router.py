from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import func, select

from app.celery_app import celery_app
from app.modules.accounts.router import ApiError
from app.modules.operations.models import PlatformProduct
from app.modules.operations.schemas import (
    PlatformProductListResponse,
    PlatformProductResponse,
    QueuedSyncResponse,
)
from app.modules.tenancy.dependencies import require_tenant_capability
from app.modules.tenancy.service import TenantContext
from app.modules.tenancy.session_scope import activate_tenant_session

operations_router = APIRouter()


@operations_router.get(
    "/products",
    response_model=PlatformProductListResponse,
)
def list_platform_products(
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("product:read"))
    ],
) -> PlatformProductListResponse:
    with request.app.state.container.session_factory() as session:
        activate_tenant_session(session, context.organization_id)
        scope = (
            PlatformProduct.organization_id == context.organization_id,
            PlatformProduct.business_space_id == context.business_space_id,
        )
        total = session.scalar(
            select(func.count()).select_from(PlatformProduct).where(*scope)
        )
        products = session.scalars(
            select(PlatformProduct)
            .where(*scope)
            .order_by(PlatformProduct.observed_at.desc(), PlatformProduct.id)
            .limit(500)
        ).all()
        return PlatformProductListResponse(
            items=[
                PlatformProductResponse(
                    id=product.id,
                    store_id=product.store_id,
                    platform_code=product.platform_code,
                    external_product_id=product.external_product_id,
                    external_offer_id=product.external_offer_id,
                    name=product.name,
                    description_category_id=product.description_category_id,
                    type_id=product.type_id,
                    visibility=product.visibility,
                    is_archived=product.is_archived,
                    moderation_status=product.moderation_status,
                    moderation_message=product.moderation_message,
                    barcodes=product.barcodes_json,
                    attributes=product.attributes_json,
                    media_urls=product.media_json,
                    observed_at=product.observed_at,
                )
                for product in products
            ],
            total=int(total or 0),
        )


@operations_router.post(
    "/ozon/catalog-sync",
    response_model=QueuedSyncResponse,
    status_code=202,
)
def start_ozon_catalog_sync(
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ],
) -> QueuedSyncResponse:
    settings = request.app.state.settings
    if not settings.ozon_read_enabled:
        raise ApiError(
            status_code=409,
            code="OZON_READ_DISABLED",
            message="Ozon 只读连接尚未启用",
        )
    if not (
        settings.ozon_client_id.get_secret_value()
        and settings.ozon_api_key.get_secret_value()
        and settings.ozon_store_reference.strip()
    ):
        raise ApiError(
            status_code=409,
            code="OZON_READ_NOT_CONFIGURED",
            message="Ozon 只读连接尚未完成安全配置",
        )
    normalized_key = idempotency_key.strip()
    try:
        celery_app.send_task(
            "operations.sync_ozon_catalog",
            args=[
                str(context.organization_id),
                str(context.business_space_id),
                str(context.account_id),
                normalized_key,
            ],
            task_id=f"operations:ozon-catalog:{context.organization_id}:{normalized_key}",
            queue="platform-sync",
        )
    except Exception as error:
        raise ApiError(
            status_code=503,
            code="PLATFORM_SYNC_QUEUE_UNAVAILABLE",
            message="平台同步队列暂时不可用",
        ) from error
    return QueuedSyncResponse(
        resource_type="OZON_CATALOG",
        status="QUEUED",
        idempotency_key=normalized_key,
        external_write=False,
    )
