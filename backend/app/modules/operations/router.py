from typing import Annotated
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import func, select

from app.celery_app import celery_app
from app.modules.accounts.router import ApiError
from app.modules.operations.models import (
    AutomationSuggestion,
    PlatformInventoryBalance,
    PlatformFinanceTransaction,
    PlatformInsightObservation,
    PlatformProduct,
    PlatformProductPrice,
    PlatformPromotion,
    PlatformOrder,
    PlatformReturnCase,
    PlatformWarehouse,
)
from app.modules.operations.dashboard import build_operations_dashboard
from app.modules.operations.automation_suggestions import (
    decide_suggestion,
    generate_suggestions,
)
from app.modules.operations.schemas import (
    CommerceInventoryResponse,
    CommerceObservationResponse,
    CommercePriceResponse,
    CommercePromotionResponse,
    CommerceWarehouseResponse,
    FulfillmentObservationResponse,
    FulfillmentOrderResponse,
    FinanceSummaryResponse,
    FinanceTransactionResponse,
    InsightObservationResponse,
    InsightSummaryResponse,
    OperationsDashboardResponse,
    AutomationDecisionRequest,
    AutomationSuggestionListResponse,
    AutomationSuggestionResponse,
    PlatformProductListResponse,
    PlatformProductResponse,
    QueuedSyncResponse,
    ReturnCaseResponse,
)
from app.modules.tenancy.dependencies import require_tenant_capability
from app.modules.tenancy.service import TenantContext
from app.modules.tenancy.session_scope import activate_tenant_session

operations_router = APIRouter()


def _suggestion_response(item: AutomationSuggestion) -> AutomationSuggestionResponse:
    return AutomationSuggestionResponse(
        id=item.id,
        suggestion_key=item.suggestion_key,
        category=item.category,
        title=item.title,
        rationale=item.rationale,
        proposed_action=item.proposed_action,
        risk_level=item.risk_level,
        status=item.status,
        external_write=item.external_write,
        execution_enabled=item.execution_enabled,
        created_at=item.created_at,
    )


@operations_router.get(
    "/automation/suggestions", response_model=AutomationSuggestionListResponse
)
def list_automation_suggestions(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("product:read"))],
) -> AutomationSuggestionListResponse:
    with request.app.state.container.session_factory.begin() as session:
        activate_tenant_session(session, context.organization_id)
        items = generate_suggestions(
            session,
            organization_id=context.organization_id,
            business_space_id=context.business_space_id,
        )
        return AutomationSuggestionListResponse(
            items=[_suggestion_response(item) for item in items]
        )


@operations_router.post(
    "/automation/suggestions/{suggestion_id}/decision",
    response_model=AutomationSuggestionResponse,
)
def record_automation_decision(
    suggestion_id: UUID,
    payload: AutomationDecisionRequest,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("import:create"))
    ],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ],
) -> AutomationSuggestionResponse:
    try:
        with request.app.state.container.session_factory.begin() as session:
            activate_tenant_session(session, context.organization_id)
            item = decide_suggestion(
                session,
                organization_id=context.organization_id,
                business_space_id=context.business_space_id,
                suggestion_id=suggestion_id,
                account_id=context.account_id,
                decision=payload.decision,
                reason=payload.reason,
                idempotency_key=idempotency_key.strip(),
            )
            return _suggestion_response(item)
    except LookupError as error:
        raise ApiError(
            status_code=404,
            code="AUTOMATION_SUGGESTION_NOT_FOUND",
            message="自动化建议不存在",
        ) from error
    except ValueError as error:
        raise ApiError(
            status_code=409,
            code="AUTOMATION_DECISION_INVALID",
            message=str(error),
        ) from error


@operations_router.get("/dashboard", response_model=OperationsDashboardResponse)
def get_operations_dashboard(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("product:read"))],
) -> OperationsDashboardResponse:
    with request.app.state.container.session_factory() as session:
        activate_tenant_session(session, context.organization_id)
        return OperationsDashboardResponse.model_validate(
            build_operations_dashboard(
                session,
                organization_id=context.organization_id,
                business_space_id=context.business_space_id,
            )
        )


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


@operations_router.get(
    "/commerce",
    response_model=CommerceObservationResponse,
)
def get_commerce_observation(
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("product:read"))
    ],
) -> CommerceObservationResponse:
    with request.app.state.container.session_factory() as session:
        activate_tenant_session(session, context.organization_id)
        scope = (
            PlatformProductPrice.organization_id == context.organization_id,
            PlatformProductPrice.business_space_id == context.business_space_id,
        )
        prices = session.scalars(
            select(PlatformProductPrice)
            .where(*scope)
            .order_by(PlatformProductPrice.observed_at.desc())
            .limit(500)
        ).all()
        inventory = session.scalars(
            select(PlatformInventoryBalance)
            .where(
                PlatformInventoryBalance.organization_id
                == context.organization_id,
                PlatformInventoryBalance.business_space_id
                == context.business_space_id,
            )
            .order_by(PlatformInventoryBalance.observed_at.desc())
            .limit(1000)
        ).all()
        warehouses = session.scalars(
            select(PlatformWarehouse)
            .where(
                PlatformWarehouse.organization_id == context.organization_id,
                PlatformWarehouse.business_space_id == context.business_space_id,
            )
            .order_by(PlatformWarehouse.observed_at.desc())
            .limit(200)
        ).all()
        promotions = session.scalars(
            select(PlatformPromotion)
            .where(
                PlatformPromotion.organization_id == context.organization_id,
                PlatformPromotion.business_space_id == context.business_space_id,
            )
            .order_by(PlatformPromotion.observed_at.desc())
            .limit(500)
        ).all()
        return CommerceObservationResponse(
            prices=[
                CommercePriceResponse(
                    external_product_id=item.external_product_id,
                    external_offer_id=item.external_offer_id,
                    currency_code=item.currency_code,
                    retail_price=item.retail_price,
                    marketing_price=item.marketing_price,
                    old_price=item.old_price,
                    min_price=item.min_price,
                    observed_at=item.observed_at,
                )
                for item in prices
            ],
            inventory=[
                CommerceInventoryResponse(
                    external_product_id=item.external_product_id,
                    external_offer_id=item.external_offer_id,
                    external_sku_id=item.external_sku_id,
                    stock_type=item.stock_type,
                    present_quantity=item.present_quantity,
                    reserved_quantity=item.reserved_quantity,
                    observed_at=item.observed_at,
                )
                for item in inventory
            ],
            warehouses=[
                CommerceWarehouseResponse(
                    external_warehouse_id=item.external_warehouse_id,
                    display_name=item.display_name,
                    warehouse_type=item.warehouse_type,
                    status=item.status,
                    observed_at=item.observed_at,
                )
                for item in warehouses
            ],
            promotions=[
                CommercePromotionResponse(
                    external_action_id=item.external_action_id,
                    title=item.title,
                    starts_at=item.starts_at,
                    ends_at=item.ends_at,
                    participating_products_count=item.participating_products_count,
                    potential_products_count=item.potential_products_count,
                    observed_at=item.observed_at,
                )
                for item in promotions
            ],
        )


@operations_router.post(
    "/ozon/commerce-sync",
    response_model=QueuedSyncResponse,
    status_code=202,
)
def start_ozon_commerce_sync(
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
            "operations.sync_ozon_commerce",
            args=[
                str(context.organization_id),
                str(context.business_space_id),
                str(context.account_id),
                normalized_key,
            ],
            task_id=(
                f"operations:ozon-commerce:"
                f"{context.organization_id}:{normalized_key}"
            ),
            queue="platform-sync",
        )
    except Exception as error:
        raise ApiError(
            status_code=503,
            code="PLATFORM_SYNC_QUEUE_UNAVAILABLE",
            message="平台同步队列暂时不可用",
        ) from error
    return QueuedSyncResponse(
        resource_type="OZON_COMMERCE",
        status="QUEUED",
        idempotency_key=normalized_key,
        external_write=False,
    )


@operations_router.get(
    "/fulfillment",
    response_model=FulfillmentObservationResponse,
)
def get_fulfillment_observation(
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("product:read"))
    ],
) -> FulfillmentObservationResponse:
    with request.app.state.container.session_factory() as session:
        activate_tenant_session(session, context.organization_id)
        orders = session.scalars(
            select(PlatformOrder)
            .where(
                PlatformOrder.organization_id == context.organization_id,
                PlatformOrder.business_space_id == context.business_space_id,
            )
            .order_by(PlatformOrder.observed_at.desc())
            .limit(1000)
        ).all()
        returns = session.scalars(
            select(PlatformReturnCase)
            .where(
                PlatformReturnCase.organization_id == context.organization_id,
                PlatformReturnCase.business_space_id == context.business_space_id,
            )
            .order_by(PlatformReturnCase.observed_at.desc())
            .limit(1000)
        ).all()
        return FulfillmentObservationResponse(
            orders=[
                FulfillmentOrderResponse(
                    external_posting_number=item.external_posting_number,
                    external_order_id=item.external_order_id,
                    fulfillment_mode=item.fulfillment_mode,
                    status=item.status,
                    substatus=item.substatus,
                    cancellation_reason=item.cancellation_reason,
                    in_process_at=item.in_process_at,
                    shipment_at=item.shipment_at,
                    delivered_at=item.delivered_at,
                    products=item.products_json,
                    observed_at=item.observed_at,
                )
                for item in orders
            ],
            returns=[
                ReturnCaseResponse(
                    external_return_id=item.external_return_id,
                    external_posting_number=item.external_posting_number,
                    status=item.status,
                    return_reason=item.return_reason,
                    return_date=item.return_date,
                    refund_amount=item.refund_amount,
                    currency_code=item.currency_code,
                    observed_at=item.observed_at,
                )
                for item in returns
            ],
        )


@operations_router.post(
    "/ozon/fulfillment-sync",
    response_model=QueuedSyncResponse,
    status_code=202,
)
def start_ozon_fulfillment_sync(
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
    normalized_key = idempotency_key.strip()
    try:
        celery_app.send_task(
            "operations.sync_ozon_fulfillment",
            args=[
                str(context.organization_id),
                str(context.business_space_id),
                str(context.account_id),
                normalized_key,
            ],
            task_id=(
                f"operations:ozon-fulfillment:"
                f"{context.organization_id}:{normalized_key}"
            ),
            queue="platform-sync",
        )
    except Exception as error:
        raise ApiError(
            status_code=503,
            code="PLATFORM_SYNC_QUEUE_UNAVAILABLE",
            message="平台同步队列暂时不可用",
        ) from error
    return QueuedSyncResponse(
        resource_type="OZON_FULFILLMENT",
        status="QUEUED",
        idempotency_key=normalized_key,
        external_write=False,
    )


@operations_router.get("/finance", response_model=FinanceSummaryResponse)
def get_finance_observation(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("product:read"))],
) -> FinanceSummaryResponse:
    with request.app.state.container.session_factory() as session:
        activate_tenant_session(session, context.organization_id)
        rows = session.scalars(
            select(PlatformFinanceTransaction)
            .where(
                PlatformFinanceTransaction.organization_id == context.organization_id,
                PlatformFinanceTransaction.business_space_id == context.business_space_id,
            )
            .order_by(PlatformFinanceTransaction.operation_at.desc())
            .limit(2000)
        ).all()
        return FinanceSummaryResponse(
            transactions=[
                FinanceTransactionResponse(
                    external_operation_id=row.external_operation_id,
                    external_posting_number=row.external_posting_number,
                    operation_type=row.operation_type,
                    operation_name=row.operation_name,
                    transaction_type=row.transaction_type,
                    accruals_for_sale=row.accruals_for_sale,
                    sale_commission=row.sale_commission,
                    amount=row.amount,
                    operation_at=row.operation_at,
                    observed_at=row.observed_at,
                ) for row in rows
            ],
            gross_sales=sum((row.accruals_for_sale for row in rows), Decimal("0")),
            commission_total=sum((row.sale_commission for row in rows), Decimal("0")),
            platform_net_result=sum((row.amount for row in rows), Decimal("0")),
            transaction_count=len(rows),
            latest_observed_at=max((row.observed_at for row in rows), default=None),
        )


@operations_router.post("/ozon/finance-sync", response_model=QueuedSyncResponse, status_code=202)
def start_ozon_finance_sync(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
) -> QueuedSyncResponse:
    if not request.app.state.settings.ozon_read_enabled:
        raise ApiError(status_code=409, code="OZON_READ_DISABLED", message="Ozon 只读连接尚未启用")
    normalized_key = idempotency_key.strip()
    try:
        celery_app.send_task(
            "operations.sync_ozon_finance",
            args=[str(context.organization_id), str(context.business_space_id), str(context.account_id), normalized_key],
            task_id=f"operations:ozon-finance:{context.organization_id}:{normalized_key}",
            queue="platform-sync",
        )
    except Exception as error:
        raise ApiError(status_code=503, code="PLATFORM_SYNC_QUEUE_UNAVAILABLE", message="平台同步队列暂时不可用") from error
    return QueuedSyncResponse(
        resource_type="OZON_FINANCE", status="QUEUED",
        idempotency_key=normalized_key, external_write=False,
    )


@operations_router.get("/insights", response_model=InsightSummaryResponse)
def get_insight_observation(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("product:read"))],
) -> InsightSummaryResponse:
    with request.app.state.container.session_factory() as session:
        activate_tenant_session(session, context.organization_id)
        rows = session.scalars(
            select(PlatformInsightObservation)
            .where(
                PlatformInsightObservation.organization_id == context.organization_id,
                PlatformInsightObservation.business_space_id == context.business_space_id,
            )
            .order_by(PlatformInsightObservation.observed_at.desc())
            .limit(2000)
        ).all()
        availability = {
            row.details_json.get("source", row.external_key): (
                row.status or "UNKNOWN"
            )
            for row in rows
            if row.source_type == "AVAILABILITY"
        }
        visible = [row for row in rows if row.source_type != "AVAILABILITY"]
        return InsightSummaryResponse(
            availability={str(key): str(value) for key, value in availability.items()},
            observations=[
                InsightObservationResponse(
                    source_type=row.source_type,
                    external_key=row.external_key,
                    label=row.label,
                    status=row.status,
                    numeric_value=row.numeric_value,
                    details=row.details_json,
                    observed_at=row.observed_at,
                )
                for row in visible
            ],
            latest_observed_at=max((row.observed_at for row in rows), default=None),
        )


@operations_router.post(
    "/ozon/insights-sync", response_model=QueuedSyncResponse, status_code=202
)
def start_ozon_insights_sync(
    request: Request,
    context: Annotated[TenantContext, Depends(require_tenant_capability("import:create"))],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=128)
    ],
) -> QueuedSyncResponse:
    if not request.app.state.settings.ozon_read_enabled:
        raise ApiError(
            status_code=409,
            code="OZON_READ_DISABLED",
            message="Ozon 只读连接尚未启用",
        )
    normalized_key = idempotency_key.strip()
    try:
        celery_app.send_task(
            "operations.sync_ozon_insights",
            args=[
                str(context.organization_id),
                str(context.business_space_id),
                str(context.account_id),
                normalized_key,
            ],
            task_id=f"operations:ozon-insights:{context.organization_id}:{normalized_key}",
            queue="platform-sync",
        )
    except Exception as error:
        raise ApiError(
            status_code=503,
            code="PLATFORM_SYNC_QUEUE_UNAVAILABLE",
            message="平台同步队列暂时不可用",
        ) from error
    return QueuedSyncResponse(
        resource_type="OZON_INSIGHTS",
        status="QUEUED",
        idempotency_key=normalized_key,
        external_write=False,
    )
