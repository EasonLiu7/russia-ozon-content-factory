from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from app.modules.catalog.applicability import (
    AssetApplicabilityError,
    AssetAssignmentSource,
    AssetView,
    CorrectionView,
    SnapshotSkuView,
    SourceAssetMappingView,
    compute_effective_asset_assignments,
)
from app.modules.catalog.types import (
    AssetKind,
    CorrectionDecisionType,
    MappingSource,
)


ACCOUNT = UUID(int=1)
PRODUCT = UUID(int=2)
SNAPSHOT = UUID(int=3)
SKU_1 = UUID(int=11)
SKU_2 = UUID(int=12)
NOW = datetime(2026, 7, 20, tzinfo=UTC)


def _sku(sku_id: UUID = SKU_1, *, account_id: UUID = ACCOUNT) -> SnapshotSkuView:
    return SnapshotSkuView(account_id, PRODUCT, SNAPSHOT, sku_id)


def _asset(value: int, kind: AssetKind = AssetKind.SKU_IMAGE) -> AssetView:
    return AssetView(ACCOUNT, PRODUCT, SNAPSHOT, UUID(int=value), kind)


def _mapping(
    asset_id: UUID,
    *,
    sku_id: UUID = SKU_1,
    source: MappingSource = MappingSource.MANIFEST_EXPLICIT,
    effective: bool = True,
) -> SourceAssetMappingView:
    return SourceAssetMappingView(
        ACCOUNT, PRODUCT, SNAPSHOT, sku_id, asset_id, source, effective
    )


def _correction(
    value: int,
    decision: CorrectionDecisionType,
    *,
    sku_id: UUID | None = None,
    asset_id: UUID | None = None,
    payload: dict[str, object] | None = None,
    supersedes_id: UUID | None = None,
    event_order: int | None = None,
    created_at: datetime = NOW,
) -> CorrectionView:
    return CorrectionView(
        id=UUID(int=value),
        account_id=ACCOUNT,
        source_product_id=PRODUCT,
        snapshot_id=SNAPSHOT,
        decision_type=decision,
        sku_id=sku_id,
        asset_id=asset_id,
        related_sku_id=None,
        payload=payload or {},
        supersedes_id=supersedes_id,
        event_order=value if event_order is None else event_order,
        created_at=created_at,
    )


def test_five_kinds_cover_every_pair_with_stable_order() -> None:
    assets = [
        _asset(25, AssetKind.PACKAGE_IMAGE),
        _asset(21, AssetKind.PRODUCT_IMAGE),
        _asset(24, AssetKind.SKU_IMAGE),
        _asset(23, AssetKind.INSTRUCTION_IMAGE),
        _asset(22, AssetKind.DETAIL_IMAGE),
    ]

    assignments = compute_effective_asset_assignments(
        snapshot_skus=[_sku(SKU_2), _sku(SKU_1)],
        assets=assets,
        source_mappings=[],
        corrections=[],
    )

    assert len(assignments) == 10
    assert [(item.sku_id, item.asset_id) for item in assignments] == sorted(
        ((sku_id, asset.id) for sku_id in (SKU_1, SKU_2) for asset in assets),
        key=lambda pair: (pair[0].bytes, pair[1].bytes),
    )
    by_asset = {asset.id: asset for asset in assets}
    for assignment in assignments:
        if by_asset[assignment.asset_id].kind is AssetKind.SKU_IMAGE:
            assert assignment.effective is False
            assert assignment.source is AssetAssignmentSource.UNASSIGNED_CANDIDATE
        else:
            assert assignment.effective is True
            assert assignment.source is AssetAssignmentSource.KIND_DEFAULT


def test_explicit_mapping_wins_and_inferred_candidate_never_becomes_effective() -> None:
    asset = _asset(20)
    assignments = compute_effective_asset_assignments(
        snapshot_skus=[_sku(SKU_1), _sku(SKU_2)],
        assets=[asset],
        source_mappings=[
            _mapping(asset.id, sku_id=SKU_1),
            _mapping(
                asset.id,
                sku_id=SKU_2,
                source=MappingSource.INFERRED_CANDIDATE,
                effective=False,
            ),
        ],
        corrections=[],
    )

    assert assignments[0].effective is True
    assert assignments[0].source is AssetAssignmentSource.MANIFEST_EXPLICIT
    assert assignments[1].effective is False
    assert assignments[1].source is AssetAssignmentSource.UNASSIGNED_CANDIDATE


def test_duplicate_pair_and_mapping_source_is_rejected() -> None:
    asset = _asset(20)
    mapping = _mapping(asset.id)

    with pytest.raises(AssetApplicabilityError):
        compute_effective_asset_assignments(
            snapshot_skus=[_sku()],
            assets=[asset],
            source_mappings=[mapping, mapping],
            corrections=[],
        )


def test_pair_manual_decision_beats_snapshot_wide_and_uses_event_order() -> None:
    asset = _asset(20)
    assignments = compute_effective_asset_assignments(
        snapshot_skus=[_sku(SKU_1), _sku(SKU_2)],
        assets=[asset],
        source_mappings=[],
        corrections=[
            _correction(1, CorrectionDecisionType.ASSET_INCLUDE, asset_id=asset.id),
            _correction(
                8,
                CorrectionDecisionType.ASSET_INCLUDE,
                sku_id=SKU_1,
                asset_id=asset.id,
            ),
            _correction(
                9,
                CorrectionDecisionType.ASSET_EXCLUDE,
                sku_id=SKU_1,
                asset_id=asset.id,
                created_at=NOW - timedelta(days=1),
            ),
        ],
    )

    assert assignments[0].effective is False
    assert assignments[0].source is AssetAssignmentSource.MANUAL_EXCLUDE
    assert assignments[0].decision_id == UUID(int=9)
    assert assignments[1].effective is True
    assert assignments[1].source is AssetAssignmentSource.MANUAL_INCLUDE
    assert assignments[1].decision_id == UUID(int=1)


def test_conflicting_created_at_does_not_change_projection_or_revoke_validity() -> None:
    asset = _asset(20)
    include = _correction(
        101,
        CorrectionDecisionType.ASSET_INCLUDE,
        sku_id=SKU_1,
        asset_id=asset.id,
        event_order=1,
        created_at=NOW + timedelta(days=1),
    )
    exclude = _correction(
        102,
        CorrectionDecisionType.ASSET_EXCLUDE,
        sku_id=SKU_1,
        asset_id=asset.id,
        event_order=2,
        created_at=NOW - timedelta(days=1),
    )
    revoke = _correction(
        103,
        CorrectionDecisionType.CORRECTION_REVOKE,
        supersedes_id=exclude.id,
        event_order=3,
        created_at=NOW - timedelta(days=2),
    )

    assignment = compute_effective_asset_assignments(
        snapshot_skus=[_sku()],
        assets=[asset],
        source_mappings=[],
        corrections=[include, exclude, revoke],
    )[0]

    assert assignment.source is AssetAssignmentSource.MANUAL_INCLUDE
    assert assignment.decision_id == include.id


def test_reclassification_changes_base_without_changing_source_asset() -> None:
    asset = _asset(20, AssetKind.SKU_IMAGE)
    correction = _correction(
        1,
        CorrectionDecisionType.ASSET_RECLASSIFY,
        asset_id=asset.id,
        payload={"kind": AssetKind.PRODUCT_IMAGE.value},
    )

    assignment = compute_effective_asset_assignments(
        snapshot_skus=[_sku()],
        assets=[asset],
        source_mappings=[],
        corrections=[correction],
    )[0]

    assert assignment.effective is True
    assert assignment.source is AssetAssignmentSource.KIND_DEFAULT
    assert assignment.decision_id == correction.id
    assert asset.kind is AssetKind.SKU_IMAGE


def test_revoke_falls_back_to_earlier_manual_decision_then_base() -> None:
    asset = _asset(20)
    include = _correction(
        1, CorrectionDecisionType.ASSET_INCLUDE, sku_id=SKU_1, asset_id=asset.id
    )
    exclude = _correction(
        2,
        CorrectionDecisionType.ASSET_EXCLUDE,
        sku_id=SKU_1,
        asset_id=asset.id,
        created_at=NOW + timedelta(seconds=1),
    )
    revoke_exclude = _correction(
        3,
        CorrectionDecisionType.CORRECTION_REVOKE,
        supersedes_id=exclude.id,
        created_at=NOW + timedelta(seconds=2),
    )
    revoke_include = _correction(
        4,
        CorrectionDecisionType.CORRECTION_REVOKE,
        supersedes_id=include.id,
        created_at=NOW + timedelta(seconds=3),
    )

    fallback = compute_effective_asset_assignments(
        snapshot_skus=[_sku()], assets=[asset], source_mappings=[],
        corrections=[include, exclude, revoke_exclude],
    )[0]
    base = compute_effective_asset_assignments(
        snapshot_skus=[_sku()], assets=[asset], source_mappings=[],
        corrections=[include, exclude, revoke_exclude, revoke_include],
    )[0]

    assert fallback.source is AssetAssignmentSource.MANUAL_INCLUDE
    assert fallback.decision_id == include.id
    assert base.effective is False
    assert base.source is AssetAssignmentSource.UNASSIGNED_CANDIDATE
    assert base.decision_id is None


@pytest.mark.parametrize("invalid", ["self", "future", "revoke", "duplicate"])
def test_invalid_revoke_history_is_rejected(invalid: str) -> None:
    asset = _asset(20)
    original = _correction(1, CorrectionDecisionType.ASSET_INCLUDE, asset_id=asset.id)
    revoke = _correction(
        2,
        CorrectionDecisionType.CORRECTION_REVOKE,
        supersedes_id=original.id,
        created_at=NOW + timedelta(seconds=1),
    )
    if invalid == "self":
        corrections = [
            _correction(
                2,
                CorrectionDecisionType.CORRECTION_REVOKE,
                supersedes_id=UUID(int=2),
                created_at=NOW + timedelta(seconds=1),
            )
        ]
    elif invalid == "future":
        corrections = [
            _correction(
                2,
                CorrectionDecisionType.CORRECTION_REVOKE,
                supersedes_id=original.id,
                event_order=0,
                created_at=NOW + timedelta(seconds=1),
            ),
            original,
        ]
    elif invalid == "revoke":
        corrections = [
            original,
            revoke,
            _correction(
                3,
                CorrectionDecisionType.CORRECTION_REVOKE,
                supersedes_id=revoke.id,
                created_at=NOW + timedelta(seconds=2),
            ),
        ]
    else:
        corrections = [
            original,
            revoke,
            _correction(
                3,
                CorrectionDecisionType.CORRECTION_REVOKE,
                supersedes_id=original.id,
                created_at=NOW + timedelta(seconds=2),
            ),
        ]

    with pytest.raises(AssetApplicabilityError):
        compute_effective_asset_assignments(
            snapshot_skus=[_sku()], assets=[asset], source_mappings=[],
            corrections=corrections,
        )


def test_cross_scope_input_is_rejected_without_echoing_data() -> None:
    with pytest.raises(AssetApplicabilityError) as raised:
        compute_effective_asset_assignments(
            snapshot_skus=[_sku(account_id=UUID(int=999))],
            assets=[_asset(20)],
            source_mappings=[],
            corrections=[],
        )

    assert str(raised.value) == "asset applicability input is invalid"
