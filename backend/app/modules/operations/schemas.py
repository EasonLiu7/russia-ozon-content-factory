from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class PlatformProductResponse(BaseModel):
    id: UUID
    store_id: UUID
    platform_code: str
    external_product_id: str
    external_offer_id: str
    name: str
    description_category_id: str | None
    type_id: str | None
    visibility: str | None
    is_archived: bool
    moderation_status: str | None
    moderation_message: str | None
    barcodes: list[str]
    attributes: list[dict[str, object]]
    media_urls: list[str]
    observed_at: datetime


class PlatformProductListResponse(BaseModel):
    items: list[PlatformProductResponse]
    total: int


class QueuedSyncResponse(BaseModel):
    resource_type: str
    status: str
    idempotency_key: str
    external_write: bool = False


class CommercePriceResponse(BaseModel):
    external_product_id: str
    external_offer_id: str | None
    currency_code: str | None
    retail_price: Decimal | None
    marketing_price: Decimal | None
    old_price: Decimal | None
    min_price: Decimal | None
    observed_at: datetime


class CommerceInventoryResponse(BaseModel):
    external_product_id: str
    external_offer_id: str | None
    external_sku_id: str
    stock_type: str
    present_quantity: int
    reserved_quantity: int
    observed_at: datetime


class CommerceWarehouseResponse(BaseModel):
    external_warehouse_id: str
    display_name: str
    warehouse_type: str
    status: str
    observed_at: datetime


class CommercePromotionResponse(BaseModel):
    external_action_id: str
    title: str
    starts_at: datetime | None
    ends_at: datetime | None
    participating_products_count: int
    potential_products_count: int
    observed_at: datetime


class CommerceObservationResponse(BaseModel):
    prices: list[CommercePriceResponse]
    inventory: list[CommerceInventoryResponse]
    warehouses: list[CommerceWarehouseResponse]
    promotions: list[CommercePromotionResponse]


class FulfillmentOrderResponse(BaseModel):
    external_posting_number: str
    external_order_id: str | None
    fulfillment_mode: str
    status: str
    substatus: str | None
    cancellation_reason: str | None
    in_process_at: datetime | None
    shipment_at: datetime | None
    delivered_at: datetime | None
    products: list[dict[str, object]]
    observed_at: datetime


class ReturnCaseResponse(BaseModel):
    external_return_id: str
    external_posting_number: str | None
    status: str
    return_reason: str | None
    return_date: datetime | None
    refund_amount: Decimal | None
    currency_code: str | None
    observed_at: datetime


class FulfillmentObservationResponse(BaseModel):
    orders: list[FulfillmentOrderResponse]
    returns: list[ReturnCaseResponse]


class FinanceTransactionResponse(BaseModel):
    external_operation_id: str
    external_posting_number: str | None
    operation_type: str
    operation_name: str | None
    transaction_type: str | None
    accruals_for_sale: Decimal
    sale_commission: Decimal
    amount: Decimal
    operation_at: datetime | None
    observed_at: datetime


class FinanceSummaryResponse(BaseModel):
    transactions: list[FinanceTransactionResponse]
    gross_sales: Decimal
    commission_total: Decimal
    platform_net_result: Decimal
    transaction_count: int
    latest_observed_at: datetime | None


class InsightObservationResponse(BaseModel):
    source_type: str
    external_key: str
    label: str
    status: str | None
    numeric_value: Decimal | None
    details: dict[str, object]
    observed_at: datetime


class InsightSummaryResponse(BaseModel):
    availability: dict[str, str]
    observations: list[InsightObservationResponse]
    latest_observed_at: datetime | None


class OperationsMetricResponse(BaseModel):
    products: int
    orders: int
    returns: int
    failed_syncs: int
    low_stock: int
    platform_net_result: Decimal


class DataFreshnessResponse(BaseModel):
    resource_type: str
    watermark_at: datetime | None
    updated_at: datetime
    status: str


class OperationsAlertResponse(BaseModel):
    code: str
    severity: str
    title: str
    count: int
    recommended_action: str


class OperationsDashboardResponse(BaseModel):
    generated_at: datetime
    metrics: OperationsMetricResponse
    freshness: list[DataFreshnessResponse]
    alerts: list[OperationsAlertResponse]


class AutomationSuggestionResponse(BaseModel):
    id: UUID
    suggestion_key: str
    category: str
    title: str
    rationale: str
    proposed_action: str
    risk_level: str
    status: str
    external_write: bool
    execution_enabled: bool
    created_at: datetime


class AutomationSuggestionListResponse(BaseModel):
    items: list[AutomationSuggestionResponse]
    execution_enabled: bool = False
    external_write: bool = False


class AutomationDecisionRequest(BaseModel):
    decision: str
    reason: str | None = None
