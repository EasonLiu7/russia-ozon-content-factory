from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.imports.enums import ImportJobStatus


class CreateImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upload_batch_id: UUID
    manifest: dict[str, object]


class ImportErrorResponse(BaseModel):
    code: str


class ImportJobView(BaseModel):
    id: UUID
    status: ImportJobStatus
    status_url: str
    retry_count: int
    next_retry_at: datetime | None
    snapshot_id: UUID | None
    snapshot_reused: bool | None
    error: ImportErrorResponse | None
    created_at: datetime
    updated_at: datetime


class ImportJobListItem(BaseModel):
    id: UUID
    status: ImportJobStatus
    supplier_product_id: str
    title_zh: str
    declared_asset_count: int
    declared_sku_count: int
    snapshot_id: UUID | None
    source_product_id: UUID | None
    retry_count: int
    next_retry_at: datetime | None
    error_code: str | None
    last_error_request_id: str | None
    created_at: datetime
    updated_at: datetime


class ImportJobListPage(BaseModel):
    items: list[ImportJobListItem]
    next_cursor: str | None
