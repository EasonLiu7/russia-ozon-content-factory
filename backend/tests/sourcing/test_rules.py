from dataclasses import replace
from decimal import Decimal

from app.modules.sourcing.rules import CandidateFacts, CollectionConditions, matches_conditions


def test_collection_conditions_cover_operational_sourcing_dimensions() -> None:
    conditions = CollectionConditions(
        category_ids=("1031912",),
        min_price=Decimal("8.00"),
        max_price=Decimal("30.00"),
        min_sales=100,
        listed_within_days=90,
        origins=("浙江", "广东"),
        max_moq=5,
        min_supplier_years=3,
        max_lead_time_days=7,
    )
    candidate = CandidateFacts(
        category_id="1031912",
        price=Decimal("18.50"),
        sales=320,
        listed_days_ago=20,
        origin="浙江",
        moq=2,
        supplier_years=6,
        lead_time_days=3,
    )

    assert matches_conditions(candidate, conditions) is True
    assert matches_conditions(replace(candidate, sales=10), conditions) is False


def test_empty_optional_conditions_do_not_reject_candidate() -> None:
    assert matches_conditions(
        CandidateFacts(category_id="x"),
        CollectionConditions(category_ids=("x",), max_items=50),
    )
