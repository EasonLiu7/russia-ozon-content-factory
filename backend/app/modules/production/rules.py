from __future__ import annotations

from dataclasses import astuple, dataclass

from app.modules.catalog.types import SkuLifecycleStatus
from app.modules.production.enums import ProductionErrorCode, ProductionSelectionStatus

if False:  # pragma: no cover
    from app.modules.production.evidence import DimensionEvidence


@dataclass(frozen=True, slots=True)
class ImageQuantities:
    main: int = 0
    scene: int = 0
    benefit: int = 0
    dimension: int = 0
    usage: int = 0
    package: int = 0
    comparison: int = 0

    @property
    def total(self) -> int:
        return sum(astuple(self))


@dataclass(frozen=True, slots=True)
class ProductionTarget:
    status: ProductionSelectionStatus
    quantities: ImageQuantities
    insufficient_reason: str | None = None


@dataclass(frozen=True, slots=True)
class SkuEligibility:
    lifecycle_status: SkuLifecycleStatus
    identity_needs_review: bool
    has_confirmed_snapshot: bool

    @property
    def is_available(self) -> bool:
        return (
            self.lifecycle_status is SkuLifecycleStatus.ACTIVE
            and not self.identity_needs_review
            and self.has_confirmed_snapshot
        )

    @classmethod
    def available(cls) -> SkuEligibility:
        return cls(SkuLifecycleStatus.ACTIVE, False, True)

    @classmethod
    def unavailable(cls) -> SkuEligibility:
        return cls(SkuLifecycleStatus.REVIEW_REQUIRED, True, False)


@dataclass(frozen=True, slots=True)
class ValidatedProductionTarget:
    status: ProductionSelectionStatus
    quantities: ImageQuantities
    insufficient_reason: str | None
    dimension_evidence: DimensionEvidence | None
    quantities_cleared: bool


class ProductionRuleError(ValueError):
    def __init__(self, code: ProductionErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


def normalize_reason(reason: str | None) -> str | None:
    if reason is None:
        return None
    normalized = reason.strip()
    return normalized or None


def validate_selected_quantities(quantities: ImageQuantities) -> None:
    if any(
        not isinstance(quantity, int)
        or isinstance(quantity, bool)
        or quantity < 0
        or quantity > 10
        for quantity in astuple(quantities)
    ):
        raise ProductionRuleError(ProductionErrorCode.QUANTITY_INVALID)
    if not 1 <= quantities.total <= 30:
        raise ProductionRuleError(ProductionErrorCode.TOTAL_LIMIT_EXCEEDED)


def validate_target(
    *,
    target: ProductionTarget,
    eligibility: SkuEligibility,
    evidence: DimensionEvidence | None,
) -> ValidatedProductionTarget:
    reason = normalize_reason(target.insufficient_reason)
    if (
        target.status is not ProductionSelectionStatus.INSUFFICIENT_DATA
        and target.insufficient_reason is not None
    ):
        raise ProductionRuleError(ProductionErrorCode.SELECTION_INVALID)
    if target.status is ProductionSelectionStatus.SELECTED:
        if not eligibility.is_available:
            raise ProductionRuleError(ProductionErrorCode.NOT_ELIGIBLE)
        validate_selected_quantities(target.quantities)
        if target.quantities.dimension > 0 and evidence is None:
            raise ProductionRuleError(ProductionErrorCode.DIMENSION_EVIDENCE_REQUIRED)
        return ValidatedProductionTarget(target.status, target.quantities, None, evidence, False)
    if target.status is ProductionSelectionStatus.INSUFFICIENT_DATA:
        if reason is None:
            raise ProductionRuleError(ProductionErrorCode.INSUFFICIENT_REASON_REQUIRED)
        if len(reason) > 500:
            raise ProductionRuleError(ProductionErrorCode.SELECTION_INVALID)
        return ValidatedProductionTarget(
            target.status, ImageQuantities(), reason, None, target.quantities.total > 0
        )
    return ValidatedProductionTarget(
        target.status, ImageQuantities(), None, None, target.quantities.total > 0
    )
