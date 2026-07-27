from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

import pytest

from app.modules.catalog.types import SkuLifecycleStatus, SnapshotStatus
from app.modules.production.eligibility import (
    ProductionSchedulingEligibility,
    SchedulingDecision,
)
from app.modules.production.enums import ProductionSelectionStatus
from app.modules.production.repository import SkuContext
from app.modules.production.rules import ImageQuantities
from app.modules.production.service import ConfigView
from tests.production.fixtures import (
    make_product,
    make_sku,
    make_snapshot,
    make_snapshot_sku,
)


ACCOUNT_ID = UUID(int=1)
PRODUCT_ID = UUID(int=10)
SNAPSHOT_ID = UUID(int=20)
SKU_ID = UUID(int=30)


@pytest.mark.parametrize(
    ("case", "expected_blockers"),
    [
        ("pending", ("SELECTION_PENDING",)),
        ("not_selected", ("SELECTION_NOT_SELECTED",)),
        ("insufficient_data", ("SELECTION_INSUFFICIENT_DATA",)),
        ("zero_quantity", ("QUANTITY_INVALID",)),
        ("over_limit", ("QUANTITY_INVALID",)),
        ("identity_review", ("SKU_NOT_ELIGIBLE",)),
        ("inactive_lifecycle", ("SKU_NOT_ELIGIBLE",)),
        ("missing_snapshot", ("SKU_NOT_ELIGIBLE",)),
        ("missing_dimension_evidence", ("DIMENSION_EVIDENCE_STALE",)),
        ("stale_dimension_evidence", ("DIMENSION_EVIDENCE_STALE",)),
    ],
)
def test_evaluate_blocks_each_non_schedulable_state(
    case: str,
    expected_blockers: tuple[str, ...],
) -> None:
    config, context = _case(case)
    decision = ProductionSchedulingEligibility.evaluate(context=context, config=config)

    assert decision.allowed is False
    assert decision.blockers == expected_blockers


def test_evaluate_returns_the_only_allowed_path() -> None:
    context = _context(dimension_attributes=[{"name_zh": "尺寸", "value_zh": "10×20 cm"}])
    config = _config(quantities=ImageQuantities(main=1, dimension=1), evidence_digest=_evidence_digest(context))

    decision = ProductionSchedulingEligibility.evaluate(context=context, config=config)

    assert decision.allowed is True
    assert decision.blockers == ()


def test_selected_config_requires_a_persisted_version() -> None:
    decision = ProductionSchedulingEligibility.evaluate(
        context=_context(),
        config=_config(version=0),
    )

    assert decision.allowed is False
    assert decision.blockers == ("CONFIG_VERSION_INVALID",)


def test_evaluate_returns_stable_deduplicated_blockers() -> None:
    decision = ProductionSchedulingEligibility.evaluate(
        context=_context(identity_needs_review=True, has_confirmed_snapshot=False),
        config=_config(
            status=ProductionSelectionStatus.NOT_SELECTED,
            quantities=ImageQuantities(main=1, dimension=1),
            requires_revalidation=True,
        ),
    )

    assert decision.allowed is False
    assert decision.blockers == (
        "SELECTION_NOT_SELECTED",
        "SKU_NOT_ELIGIBLE",
        "DIMENSION_EVIDENCE_STALE",
    )


def test_blocked_decision_does_not_cross_the_schedule_port() -> None:
    spy = _ScheduleSpy()
    context = _context()
    decision = ProductionSchedulingEligibility.evaluate(
        context=context,
        config=_config(status=ProductionSelectionStatus.NOT_SELECTED),
    )

    _schedule_if_allowed(decision=decision, sku_id=context.sku.id, schedule=spy.schedule)

    assert spy.sku_ids == []


def _config(
    *,
    status: ProductionSelectionStatus = ProductionSelectionStatus.SELECTED,
    quantities: ImageQuantities = ImageQuantities(main=1),
    evidence_digest: str | None = None,
    requires_revalidation: bool = False,
    version: int = 1,
) -> ConfigView:
    has_dimension = quantities.dimension > 0
    return ConfigView(
        version=version,
        selection_status=status,
        quantities=quantities,
        dimension_evidence_snapshot_id=SNAPSHOT_ID if has_dimension else None,
        dimension_evidence_digest=evidence_digest if has_dimension else None,
        requires_revalidation=requires_revalidation,
        blockers=(),
    )


def _case(case: str) -> tuple[ConfigView, SkuContext]:
    if case == "pending":
        return _config(status=ProductionSelectionStatus.PENDING), _context()
    if case == "not_selected":
        return _config(status=ProductionSelectionStatus.NOT_SELECTED), _context()
    if case == "insufficient_data":
        return _config(status=ProductionSelectionStatus.INSUFFICIENT_DATA), _context()
    if case == "zero_quantity":
        return _config(quantities=ImageQuantities()), _context()
    if case == "over_limit":
        return _config(
            quantities=ImageQuantities(main=10, scene=10, benefit=10, usage=1)
        ), _context()
    if case == "identity_review":
        return _config(), _context(identity_needs_review=True)
    if case == "inactive_lifecycle":
        return _config(), _context(lifecycle_status=SkuLifecycleStatus.REVIEW_REQUIRED)
    if case == "missing_snapshot":
        return _config(), _context(has_confirmed_snapshot=False)
    if case == "missing_dimension_evidence":
        return _config(quantities=ImageQuantities(main=1, dimension=1)), _context(
            dimension_attributes=[]
        )
    if case == "stale_dimension_evidence":
        return _config(
            quantities=ImageQuantities(main=1, dimension=1),
            evidence_digest="f" * 64,
        ), _context(dimension_attributes=[{"name_zh": "尺寸", "value_zh": "10×20 cm"}])
    raise AssertionError(f"unknown test case: {case}")


def _context(
    *,
    identity_needs_review: bool = False,
    lifecycle_status: SkuLifecycleStatus = SkuLifecycleStatus.ACTIVE,
    has_confirmed_snapshot: bool = True,
    dimension_attributes: list[dict[str, object]] | None = None,
) -> SkuContext:
    product = make_product(
        account_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        supplier_product_id="product",
    )
    sku = make_sku(
        account_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        sku_id=SKU_ID,
        last_seen_snapshot_id=SNAPSHOT_ID if has_confirmed_snapshot else None,
    )
    sku.identity_needs_review = identity_needs_review
    sku.lifecycle_status = lifecycle_status
    if not has_confirmed_snapshot:
        return SkuContext(product, sku, None, None, None)
    snapshot = make_snapshot(
        account_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        snapshot_id=SNAPSHOT_ID,
        digest="a" * 64,
        status=SnapshotStatus.CONFIRMED,
    )
    snapshot_sku = make_snapshot_sku(
        account_id=ACCOUNT_ID,
        product_id=PRODUCT_ID,
        snapshot_id=SNAPSHOT_ID,
        snapshot_sku_id=UUID(int=40),
        sku_id=SKU_ID,
        attributes_json=dimension_attributes or [],
    )
    return SkuContext(product, sku, snapshot, snapshot_sku, None)


def _evidence_digest(context: SkuContext) -> str:
    from app.modules.production.evidence import detect_dimension_evidence

    assert context.snapshot is not None
    assert context.snapshot_sku is not None
    evidence = detect_dimension_evidence(
        account_id=context.sku.account_id,
        source_product_id=context.sku.source_product_id,
        sku_id=context.sku.id,
        snapshot_id=context.snapshot.id,
        attributes=context.snapshot_sku.attributes_json,
    )
    assert evidence is not None
    return evidence.digest


class _ScheduleSpy:
    def __init__(self) -> None:
        self.sku_ids: list[UUID] = []

    def schedule(self, sku_id: UUID) -> None:
        self.sku_ids.append(sku_id)


def _schedule_if_allowed(
    *, decision: SchedulingDecision, sku_id: UUID, schedule: Callable[[UUID], None]
) -> None:
    if decision.allowed:
        schedule(sku_id)
