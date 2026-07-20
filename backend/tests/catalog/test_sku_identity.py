from uuid import UUID

import pytest

from app.modules.catalog.identity import (
    IdentityDecisionKind,
    ObservedSku,
    SkuIdentityView,
    resolve_sku_identity,
)
from app.modules.catalog.types import SkuIdentityKind, SkuLifecycleStatus


ATTRS = (("颜色", "红色"),)
DIGEST = "a" * 64


def _view(
    value: int,
    *,
    supplier_id: str | None,
    identity_value: str,
    latest_digest: str | None = DIGEST,
    status: SkuLifecycleStatus = SkuLifecycleStatus.ACTIVE,
) -> SkuIdentityView:
    return SkuIdentityView(
        id=UUID(int=value),
        supplier_sku_id=supplier_id,
        identity_kind=(
            SkuIdentityKind.SUPPLIER_ID
            if supplier_id is not None
            else SkuIdentityKind.ATTRIBUTE_DIGEST
        ),
        identity_value=identity_value,
        identity_needs_review=supplier_id is None,
        lifecycle_status=status,
        latest_attributes_digest=latest_digest,
    )


@pytest.mark.parametrize(
    ("observed", "existing", "expected_kind", "expected_id", "needs_review"),
    [
        (
            ObservedSku("supplier-1", ATTRS, DIGEST),
            [_view(1, supplier_id="supplier-1", identity_value="supplier-1")],
            IdentityDecisionKind.REUSE_EXACT,
            UUID(int=1),
            False,
        ),
        (
            ObservedSku(None, ATTRS, DIGEST),
            [_view(2, supplier_id=None, identity_value=DIGEST)],
            IdentityDecisionKind.REUSE_EXACT,
            UUID(int=2),
            True,
        ),
    ],
)
def test_exact_identity_is_reused(
    observed: ObservedSku,
    existing: list[SkuIdentityView],
    expected_kind: IdentityDecisionKind,
    expected_id: UUID,
    needs_review: bool,
) -> None:
    decision = resolve_sku_identity(observed, existing)

    assert decision.kind is expected_kind
    assert decision.existing_sku_id == expected_id
    assert decision.candidate_existing_sku_ids == ()
    assert decision.needs_review is needs_review


def test_changed_supplier_id_with_exact_latest_attributes_creates_sorted_candidates() -> None:
    existing = [
        _view(9, supplier_id="old-9", identity_value="old-9"),
        _view(3, supplier_id="old-3", identity_value="old-3"),
    ]

    first = resolve_sku_identity(ObservedSku("new", ATTRS, DIGEST), existing)
    second = resolve_sku_identity(ObservedSku("new", ATTRS, DIGEST), list(reversed(existing)))

    assert first == second
    assert first.kind is IdentityDecisionKind.CREATE_WITH_CANDIDATE
    assert first.identity_kind is SkuIdentityKind.SUPPLIER_ID
    assert first.identity_value == "new"
    assert first.existing_sku_id is None
    assert first.candidate_existing_sku_ids == (UUID(int=3), UUID(int=9))
    assert first.needs_review is True


@pytest.mark.parametrize(
    "changed_attributes",
    [
        (("颜色", "酒红色"),),
        (("尺码", "加大码"),),
        (("材质", "COTTON"),),
        (("长度", "10厘米"),),
    ],
)
def test_similar_text_case_and_units_never_create_candidates(
    changed_attributes: tuple[tuple[str, str], ...],
) -> None:
    existing = [_view(1, supplier_id="old", identity_value="old")]
    observed = ObservedSku("new", changed_attributes, "b" * 64)

    decision = resolve_sku_identity(observed, existing)

    assert decision.kind is IdentityDecisionKind.CREATE_NEW
    assert decision.candidate_existing_sku_ids == ()


def test_no_historical_observation_or_changed_digest_creates_new_identity() -> None:
    existing = [
        _view(1, supplier_id="old-1", identity_value="old-1", latest_digest=None),
        _view(2, supplier_id="old-2", identity_value="old-2", latest_digest="b" * 64),
    ]

    decision = resolve_sku_identity(ObservedSku("new", ATTRS, DIGEST), existing)

    assert decision.kind is IdentityDecisionKind.CREATE_NEW
    assert decision.needs_review is False


def test_retired_exact_supplier_id_is_a_reappearance_not_reuse() -> None:
    retired = _view(
        1,
        supplier_id="supplier-1",
        identity_value="supplier-1",
        status=SkuLifecycleStatus.RETIRED_CONFIRMED,
    )

    decision = resolve_sku_identity(ObservedSku("supplier-1", ATTRS, DIGEST), [retired])

    assert decision.kind is IdentityDecisionKind.RETIRED_REAPPEARANCE
    assert decision.identity_kind is SkuIdentityKind.ATTRIBUTE_DIGEST
    assert decision.identity_value == DIGEST
    assert decision.existing_sku_id is None
    assert decision.candidate_existing_sku_ids == (retired.id,)
    assert decision.needs_review is True
