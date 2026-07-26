from __future__ import annotations

import pytest

from app.modules.production.enums import ProductionErrorCode, ProductionSelectionStatus
from app.modules.production.rules import (
    ImageQuantities,
    ProductionRuleError,
    ProductionTarget,
    SkuEligibility,
    validate_target,
)


def test_selected_requires_between_one_and_thirty_images() -> None:
    with pytest.raises(ProductionRuleError) as empty:
        validate_target(
            target=ProductionTarget(ProductionSelectionStatus.SELECTED, ImageQuantities()),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert empty.value.code is ProductionErrorCode.QUANTITY_INVALID

    valid = validate_target(
        target=ProductionTarget(
            ProductionSelectionStatus.SELECTED,
            ImageQuantities(main=10, scene=10, benefit=10),
        ),
        eligibility=SkuEligibility.available(),
        evidence=None,
    )
    assert valid.quantities.total == 30


@pytest.mark.parametrize("quantity", [-1, 11])
def test_selected_rejects_out_of_range_quantity(quantity: int) -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(
                ProductionSelectionStatus.SELECTED, ImageQuantities(main=quantity)
            ),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.QUANTITY_INVALID


@pytest.mark.parametrize("quantity", [1.5, True, "1"])
def test_selected_rejects_non_integer_quantities(quantity: object) -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(
                ProductionSelectionStatus.SELECTED,
                ImageQuantities(main=quantity),  # type: ignore[arg-type]
            ),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.QUANTITY_INVALID


def test_selected_rejects_total_above_thirty() -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(
                ProductionSelectionStatus.SELECTED,
                ImageQuantities(main=10, scene=10, benefit=10, usage=1),
            ),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.QUANTITY_INVALID


def test_non_selected_status_clears_quantities() -> None:
    result = validate_target(
        target=ProductionTarget(ProductionSelectionStatus.PENDING, ImageQuantities(main=1)),
        eligibility=SkuEligibility.available(),
        evidence=None,
    )
    assert result.quantities == ImageQuantities()
    assert result.quantities_cleared is True


def test_insufficient_data_requires_a_reason() -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(ProductionSelectionStatus.INSUFFICIENT_DATA, ImageQuantities()),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.INSUFFICIENT_REASON_REQUIRED


def test_non_insufficient_status_rejects_a_reason() -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(
                ProductionSelectionStatus.PENDING,
                ImageQuantities(),
                insufficient_reason="missing source dimensions",
            ),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.INSUFFICIENT_REASON_INVALID


def test_dimension_images_require_dimension_evidence() -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(
                ProductionSelectionStatus.SELECTED, ImageQuantities(dimension=1)
            ),
            eligibility=SkuEligibility.available(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.DIMENSION_EVIDENCE_REQUIRED


def test_non_selected_status_clears_quantities_without_mutating_input() -> None:
    target = ProductionTarget(
        ProductionSelectionStatus.NOT_SELECTED,
        ImageQuantities(main=1),
    )

    result = validate_target(
        target=target,
        eligibility=SkuEligibility.available(),
        evidence=None,
    )

    assert result.quantities == ImageQuantities()
    assert result.quantities_cleared is True
    assert target.quantities.total == 1


def test_unavailable_sku_cannot_be_selected() -> None:
    with pytest.raises(ProductionRuleError) as result:
        validate_target(
            target=ProductionTarget(ProductionSelectionStatus.SELECTED, ImageQuantities(main=1)),
            eligibility=SkuEligibility.unavailable(),
            evidence=None,
        )
    assert result.value.code is ProductionErrorCode.NOT_ELIGIBLE
