from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.modules.sourcing.enums import (
    SourceIntakeItemStatus,
    SourceIntakeMode,
    SourceIntakeTaskStatus,
)
from app.modules.sourcing.service import SourceIntakeItemView, SourceIntakeTaskView


class CreateSourceIntakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_urls: Annotated[list[str], Field(min_length=1, max_length=500)]

    @field_validator("source_urls")
    @classmethod
    def reject_blank_urls(cls, values: list[str]) -> list[str]:
        if any(not value.strip() for value in values):
            raise ValueError("source URL must not be blank")
        return values


class AttachSnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: UUID
    expected_version: Annotated[StrictInt, Field(ge=1)]


class SourceIntakeItemResponse(BaseModel):
    id: UUID
    position: int
    submitted_url: str
    canonical_url: str | None
    source_platform: str | None
    supplier_product_id: str | None
    status: SourceIntakeItemStatus
    source_product_id: UUID | None
    snapshot_id: UUID | None
    failure_code: str | None
    row_version: int

    @classmethod
    def from_view(cls, view: SourceIntakeItemView) -> "SourceIntakeItemResponse":
        return cls(**{field: getattr(view, field) for field in cls.model_fields})


class SourceIntakeTaskResponse(BaseModel):
    id: UUID
    mode: SourceIntakeMode
    status: SourceIntakeTaskStatus
    total_count: int
    accepted_count: int
    failed_count: int
    items: list[SourceIntakeItemResponse]

    @classmethod
    def from_view(cls, view: SourceIntakeTaskView) -> "SourceIntakeTaskResponse":
        return cls(
            id=view.id,
            mode=view.mode,
            status=view.status,
            total_count=view.total_count,
            accepted_count=view.accepted_count,
            failed_count=view.failed_count,
            items=[SourceIntakeItemResponse.from_view(item) for item in view.items],
        )


class SourceIntakeTaskListResponse(BaseModel):
    tasks: list[SourceIntakeTaskResponse]

