"""Pure eligibility checks for downstream SKU production scheduling."""

from __future__ import annotations

from dataclasses import astuple, dataclass

from app.modules.catalog.types import SkuLifecycleStatus, SnapshotStatus
from app.modules.production.enums import ProductionSelectionStatus
from app.modules.production.evidence import detect_dimension_evidence, evidence_is_current
from app.modules.production.repository import SkuContext
from app.modules.production.service import ConfigView


@dataclass(frozen=True, slots=True)
class SchedulingDecision:
    allowed: bool
    blockers: tuple[str, ...]


class ProductionSchedulingEligibility:
    """Decides whether a SKU may cross the downstream scheduling boundary."""

    @staticmethod
    def evaluate(*, context: SkuContext, config: ConfigView) -> SchedulingDecision:
        blockers: list[str] = []

        _append_selection_blocker(blockers, config.selection_status)
        if config.selection_status is ProductionSelectionStatus.SELECTED:
            if not _has_valid_selected_quantities(config):
                blockers.append("QUANTITY_INVALID")
            if config.version < 1:
                blockers.append("CONFIG_VERSION_INVALID")

        if not _sku_is_eligible(context):
            blockers.append("SKU_NOT_ELIGIBLE")

        if config.quantities.dimension > 0 and not _has_current_dimension_evidence(context, config):
            blockers.append("DIMENSION_EVIDENCE_STALE")

        stable_blockers = tuple(dict.fromkeys(blockers))
        return SchedulingDecision(allowed=not stable_blockers, blockers=stable_blockers)


def _append_selection_blocker(
    blockers: list[str], selection_status: ProductionSelectionStatus
) -> None:
    blockers_by_status = {
        ProductionSelectionStatus.PENDING: "SELECTION_PENDING",
        ProductionSelectionStatus.NOT_SELECTED: "SELECTION_NOT_SELECTED",
        ProductionSelectionStatus.INSUFFICIENT_DATA: "SELECTION_INSUFFICIENT_DATA",
    }
    blocker = blockers_by_status.get(selection_status)
    if blocker is not None:
        blockers.append(blocker)


def _has_valid_selected_quantities(config: ConfigView) -> bool:
    quantities = astuple(config.quantities)
    return (
        all(
            isinstance(quantity, int)
            and not isinstance(quantity, bool)
            and 0 <= quantity <= 10
            for quantity in quantities
        )
        and 1 <= config.quantities.total <= 30
    )


def _sku_is_eligible(context: SkuContext) -> bool:
    snapshot = context.snapshot
    return (
        context.sku.lifecycle_status is SkuLifecycleStatus.ACTIVE
        and not context.sku.identity_needs_review
        and snapshot is not None
        and snapshot.status is SnapshotStatus.CONFIRMED
        and context.sku.last_seen_snapshot_id == snapshot.id
    )


def _has_current_dimension_evidence(context: SkuContext, config: ConfigView) -> bool:
    if (
        config.requires_revalidation
        or config.dimension_evidence_snapshot_id is None
        or config.dimension_evidence_digest is None
        or context.snapshot is None
        or context.snapshot_sku is None
    ):
        return False
    evidence = detect_dimension_evidence(
        account_id=context.sku.account_id,
        source_product_id=context.sku.source_product_id,
        sku_id=context.sku.id,
        snapshot_id=context.snapshot.id,
        attributes=context.snapshot_sku.attributes_json,
    )
    return evidence_is_current(
        stored_snapshot_id=config.dimension_evidence_snapshot_id,
        stored_digest=config.dimension_evidence_digest,
        current_snapshot_id=context.snapshot.id,
        current_evidence=evidence,
    )
