from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.billing.enums import (
    AiLedgerEntryKind,
    StorageCategory,
    SubscriptionStatus,
)


class SubscriptionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_code: str
    status: SubscriptionStatus
    price_version: str
    amount_microunits: int
    currency: str
    current_period_started_at: datetime
    current_period_ends_at: datetime


class AiLedgerEntryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    kind: AiLedgerEntryKind
    amount_microunits: int
    price_version: str
    reference_type: str
    reference_id: str
    created_at: datetime


class AiResourceProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str
    balance_microunits: int
    entries: list[AiLedgerEntryView]


class StorageLedgerEntryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    category: StorageCategory
    byte_seconds: int
    price_version: str
    object_reference: str
    recorded_at: datetime


class StorageResourceProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_byte_seconds: int
    by_category: dict[StorageCategory, int]
    entries: list[StorageLedgerEntryView]


class BillingOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    billing_mode: Literal["NON_PRODUCTION"] = "NON_PRODUCTION"
    organization_id: UUID
    subscription: SubscriptionView
    ai_resource: AiResourceProjection
    storage_resource: StorageResourceProjection
