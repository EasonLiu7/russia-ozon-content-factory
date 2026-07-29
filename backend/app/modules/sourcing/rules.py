from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class CollectionConditions:
    category_ids: tuple[str, ...]
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    min_sales: int | None = None
    listed_within_days: int | None = None
    origins: tuple[str, ...] = ()
    max_moq: int | None = None
    min_supplier_years: int | None = None
    max_lead_time_days: int | None = None
    max_items: int = 100

    def to_json(self) -> dict[str, object]:
        value = asdict(self)
        for key in ("min_price", "max_price"):
            if value[key] is not None:
                value[key] = str(value[key])
        value["category_ids"] = list(self.category_ids)
        value["origins"] = list(self.origins)
        return value

    @classmethod
    def from_json(cls, value: dict[str, Any]) -> "CollectionConditions":
        return cls(
            category_ids=tuple(str(item) for item in value["category_ids"]),
            min_price=_decimal(value.get("min_price")),
            max_price=_decimal(value.get("max_price")),
            min_sales=_integer(value.get("min_sales")),
            listed_within_days=_integer(value.get("listed_within_days")),
            origins=tuple(str(item) for item in value.get("origins", [])),
            max_moq=_integer(value.get("max_moq")),
            min_supplier_years=_integer(value.get("min_supplier_years")),
            max_lead_time_days=_integer(value.get("max_lead_time_days")),
            max_items=int(value.get("max_items", 100)),
        )


@dataclass(frozen=True, slots=True)
class CandidateFacts:
    category_id: str
    price: Decimal | None = None
    sales: int | None = None
    listed_days_ago: int | None = None
    origin: str | None = None
    moq: int | None = None
    supplier_years: int | None = None
    lead_time_days: int | None = None


def matches_conditions(candidate: CandidateFacts, conditions: CollectionConditions) -> bool:
    checks = (
        candidate.category_id in conditions.category_ids,
        _min(candidate.price, conditions.min_price),
        _max(candidate.price, conditions.max_price),
        _min(candidate.sales, conditions.min_sales),
        _max(candidate.listed_days_ago, conditions.listed_within_days),
        not conditions.origins or candidate.origin in conditions.origins,
        _max(candidate.moq, conditions.max_moq),
        _min(candidate.supplier_years, conditions.min_supplier_years),
        _max(candidate.lead_time_days, conditions.max_lead_time_days),
    )
    return all(checks)


def validate_conditions(conditions: CollectionConditions) -> None:
    if not conditions.category_ids or len(conditions.category_ids) > 100:
        raise ValueError("SOURCE_RULE_CATEGORY_INVALID")
    if conditions.min_price is not None and conditions.min_price < 0:
        raise ValueError("SOURCE_RULE_PRICE_INVALID")
    if conditions.max_price is not None and conditions.max_price < 0:
        raise ValueError("SOURCE_RULE_PRICE_INVALID")
    if (
        conditions.min_price is not None
        and conditions.max_price is not None
        and conditions.min_price > conditions.max_price
    ):
        raise ValueError("SOURCE_RULE_PRICE_INVALID")
    for value in (
        conditions.min_sales,
        conditions.listed_within_days,
        conditions.max_moq,
        conditions.min_supplier_years,
        conditions.max_lead_time_days,
    ):
        if value is not None and value < 0:
            raise ValueError("SOURCE_RULE_CONDITION_INVALID")
    if not 1 <= conditions.max_items <= 500:
        raise ValueError("SOURCE_RULE_LIMIT_INVALID")


def _min(actual: Decimal | int | None, expected: Decimal | int | None) -> bool:
    return expected is None or (actual is not None and actual >= expected)


def _max(actual: Decimal | int | None, expected: Decimal | int | None) -> bool:
    return expected is None or (actual is not None and actual <= expected)


def _decimal(value: object) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _integer(value: object) -> int | None:
    return None if value is None else int(str(value))

