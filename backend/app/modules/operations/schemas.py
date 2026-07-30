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
