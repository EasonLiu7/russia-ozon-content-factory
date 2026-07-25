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
