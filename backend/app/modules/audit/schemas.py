from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel


class AuditEntityType(StrEnum):
    IMPORT_JOB = "import_job"
    SKU_PRODUCTION_CONFIG = "sku_production_config"


class AuditEventView(BaseModel):
    id: UUID
    action: str
    entity_type: AuditEntityType
    entity_id: UUID
    request_id: str
    before_digest: str | None
    after_digest: str | None
    context: dict[str, object]
    created_at: datetime


class AuditEventPage(BaseModel):
    items: list[AuditEventView]
    next_cursor: str | None
