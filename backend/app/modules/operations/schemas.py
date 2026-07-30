from datetime import datetime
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
