from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.modules.evidence.enums import FactDecisionAction, FactScope, FactStatus
from app.modules.evidence.service import FactListView, FactPackageView, FactView


ShortText = Annotated[str, Field(min_length=1, max_length=120)]


class CreateFactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_key: ShortText
    value: Annotated[str, Field(min_length=1, max_length=4000)]
    normalized_value: Annotated[str, Field(min_length=1, max_length=4000)]
    unit: Annotated[str | None, Field(max_length=40)] = None
    language: Annotated[str, Field(min_length=2, max_length=16)]
    scope: FactScope
    sku_id: UUID | None = None
    source_kind: Annotated[str, Field(min_length=1, max_length=40)]
    source_ref: Annotated[str, Field(min_length=1, max_length=2000)]
    confidence: Annotated[float, Field(ge=0, le=1)]
    high_risk: bool = False

    @field_validator(
        "fact_key",
        "value",
        "normalized_value",
        "language",
        "source_kind",
        "source_ref",
    )
    @classmethod
    def strip_required(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class FactDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal[FactDecisionAction.CONFIRM, FactDecisionAction.REJECT]
    expected_version: Annotated[StrictInt, Field(ge=1)]
    reason: Annotated[str, Field(min_length=1, max_length=1000)]

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("must not be blank")
        return stripped


class ResolveConflictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chosen_fact_id: UUID
    competing_fact_ids: Annotated[list[UUID], Field(min_length=1, max_length=100)]
    expected_versions: dict[UUID, Annotated[StrictInt, Field(ge=1)]]
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class FactResponse(BaseModel):
    id: UUID
    product_id: UUID
    sku_id: UUID | None
    fact_key: str
    value: str
    normalized_value: str
    unit: str | None
    language: str
    scope: FactScope
    source_kind: str
    source_ref: str
    confidence: float
    high_risk: bool
    status: FactStatus
    row_version: int

    @classmethod
    def from_view(cls, view: FactView) -> "FactResponse":
        return cls(**{field: getattr(view, field) for field in cls.model_fields})


class FactSummaryResponse(BaseModel):
    total: int
    pending: int
    confirmed: int
    rejected: int
    conflicts: int


class FactListResponse(BaseModel):
    facts: list[FactResponse]
    conflicting_fact_ids: list[UUID]
    summary: FactSummaryResponse

    @classmethod
    def from_view(cls, view: FactListView) -> "FactListResponse":
        facts = [FactResponse.from_view(item) for item in view.facts]
        return cls(
            facts=facts,
            conflicting_fact_ids=[item.id for item in view.conflicting_facts],
            summary=FactSummaryResponse(
                total=len(facts),
                pending=sum(item.status is FactStatus.PENDING for item in facts),
                confirmed=sum(item.status is FactStatus.CONFIRMED for item in facts),
                rejected=sum(item.status is FactStatus.REJECTED for item in facts),
                conflicts=len(view.conflicting_facts),
            ),
        )


class FactPackageResponse(BaseModel):
    id: UUID
    product_id: UUID
    version: int
    digest: str
    fact_count: int
    payload: dict[str, object]

    @classmethod
    def from_view(cls, view: FactPackageView) -> "FactPackageResponse":
        facts = view.payload.get("facts")
        return cls(
            id=view.id,
            product_id=view.product_id,
            version=view.version,
            digest=view.digest,
            fact_count=len(facts) if isinstance(facts, list) else 0,
            payload=view.payload,
        )

