from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.modules.sourcing.automation_service import RuleView, RunView
from app.modules.sourcing.rules import CollectionConditions


class ConditionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_ids: Annotated[list[str], Field(min_length=1, max_length=100)]
    min_price: Annotated[Decimal | None, Field(ge=0)] = None
    max_price: Annotated[Decimal | None, Field(ge=0)] = None
    min_sales: Annotated[int | None, Field(ge=0)] = None
    listed_within_days: Annotated[int | None, Field(ge=0)] = None
    origins: Annotated[list[str], Field(max_length=50)] = []
    max_moq: Annotated[int | None, Field(ge=0)] = None
    min_supplier_years: Annotated[int | None, Field(ge=0)] = None
    max_lead_time_days: Annotated[int | None, Field(ge=0)] = None
    max_items: Annotated[int, Field(ge=1, le=500)] = 100

    def to_domain(self) -> CollectionConditions:
        return CollectionConditions(
            category_ids=tuple(self.category_ids),
            min_price=self.min_price,
            max_price=self.max_price,
            min_sales=self.min_sales,
            listed_within_days=self.listed_within_days,
            origins=tuple(self.origins),
            max_moq=self.max_moq,
            min_supplier_years=self.min_supplier_years,
            max_lead_time_days=self.max_lead_time_days,
            max_items=self.max_items,
        )


class CreateRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(min_length=1, max_length=120)]
    conditions: ConditionsRequest


class ToggleRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    expected_version: Annotated[StrictInt, Field(ge=1)]


class RuleResponse(BaseModel):
    id: UUID
    name: str
    conditions: dict[str, object]
    enabled: bool
    version: int

    @classmethod
    def from_view(cls, value: RuleView) -> "RuleResponse":
        return cls(
            id=value.id,
            name=value.name,
            conditions=value.conditions.to_json(),
            enabled=value.enabled,
            version=value.version,
        )


class RunResponse(BaseModel):
    id: UUID
    rule_id: UUID
    rule_version: int
    status: str
    max_items: int
    accepted_count: int
    rejected_count: int

    @classmethod
    def from_view(cls, value: RunView) -> "RunResponse":
        return cls(**{field: getattr(value, field) for field in cls.model_fields})

