from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from app.modules.catalog.types import (
    AssetKind,
    CorrectionDecisionType,
    MappingSource,
)


class AssetApplicabilityError(ValueError):
    def __init__(self) -> None:
        super().__init__("asset applicability input is invalid")


class AssetAssignmentSource(StrEnum):
    MANUAL_INCLUDE = "MANUAL_INCLUDE"
    MANUAL_EXCLUDE = "MANUAL_EXCLUDE"
    MANIFEST_EXPLICIT = "MANIFEST_EXPLICIT"
    KIND_DEFAULT = "KIND_DEFAULT"
    UNASSIGNED_CANDIDATE = "UNASSIGNED_CANDIDATE"


@dataclass(frozen=True, slots=True)
class SnapshotSkuView:
    account_id: UUID
    source_product_id: UUID
    snapshot_id: UUID
    sku_id: UUID


@dataclass(frozen=True, slots=True)
class AssetView:
    account_id: UUID
    source_product_id: UUID
    snapshot_id: UUID
    id: UUID
    kind: AssetKind


@dataclass(frozen=True, slots=True)
class SourceAssetMappingView:
    account_id: UUID
    source_product_id: UUID
    snapshot_id: UUID
    sku_id: UUID
    asset_id: UUID
    mapping_source: MappingSource
    is_effective_by_source: bool


@dataclass(frozen=True, slots=True)
class CorrectionView:
    id: UUID
    account_id: UUID
    source_product_id: UUID
    snapshot_id: UUID
    decision_type: CorrectionDecisionType
    sku_id: UUID | None
    asset_id: UUID | None
    related_sku_id: UUID | None
    payload: dict[str, object]
    supersedes_id: UUID | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class EffectiveAssetAssignment:
    sku_id: UUID
    asset_id: UUID
    effective: bool
    source: AssetAssignmentSource
    decision_id: UUID | None


_DEFAULT_KINDS = {
    AssetKind.PRODUCT_IMAGE,
    AssetKind.DETAIL_IMAGE,
    AssetKind.INSTRUCTION_IMAGE,
    AssetKind.PACKAGE_IMAGE,
}
_MANUAL_ASSIGNMENTS = {
    CorrectionDecisionType.ASSET_INCLUDE,
    CorrectionDecisionType.ASSET_EXCLUDE,
}


def compute_effective_asset_assignments(
    *,
    snapshot_skus: Sequence[SnapshotSkuView],
    assets: Sequence[AssetView],
    source_mappings: Sequence[SourceAssetMappingView],
    corrections: Sequence[CorrectionView],
) -> tuple[EffectiveAssetAssignment, ...]:
    _validate_inputs(snapshot_skus, assets, source_mappings, corrections)
    revoked = _revoked_correction_ids(corrections)
    active = [
        correction
        for correction in corrections
        if correction.id not in revoked
        and correction.decision_type is not CorrectionDecisionType.CORRECTION_REVOKE
    ]
    mappings = {
        (mapping.sku_id, mapping.asset_id, mapping.mapping_source): mapping
        for mapping in source_mappings
    }
    result: list[EffectiveAssetAssignment] = []
    for sku in snapshot_skus:
        for asset in assets:
            result.append(_assignment(sku, asset, mappings, active))
    return tuple(
        sorted(result, key=lambda item: (item.sku_id.bytes, item.asset_id.bytes))
    )


def _validate_inputs(
    snapshot_skus: Sequence[SnapshotSkuView],
    assets: Sequence[AssetView],
    mappings: Sequence[SourceAssetMappingView],
    corrections: Sequence[CorrectionView],
) -> None:
    all_items: list[object] = [*snapshot_skus, *assets, *mappings, *corrections]
    if all_items:
        first = all_items[0]
        expected = (
            first.account_id,  # type: ignore[attr-defined]
            first.source_product_id,  # type: ignore[attr-defined]
            first.snapshot_id,  # type: ignore[attr-defined]
        )
        if any(
            (item.account_id, item.source_product_id, item.snapshot_id) != expected  # type: ignore[attr-defined]
            for item in all_items
        ):
            raise AssetApplicabilityError
    sku_ids = {sku.sku_id for sku in snapshot_skus}
    asset_ids = {asset.id for asset in assets}
    if len(sku_ids) != len(snapshot_skus) or len(asset_ids) != len(assets):
        raise AssetApplicabilityError
    mapping_keys: set[tuple[UUID, UUID, MappingSource]] = set()
    for mapping in mappings:
        key = (mapping.sku_id, mapping.asset_id, mapping.mapping_source)
        if key in mapping_keys or mapping.sku_id not in sku_ids or mapping.asset_id not in asset_ids:
            raise AssetApplicabilityError
        mapping_keys.add(key)
    correction_ids = {correction.id for correction in corrections}
    if len(correction_ids) != len(corrections):
        raise AssetApplicabilityError
    for correction in corrections:
        if correction.decision_type in _MANUAL_ASSIGNMENTS:
            if correction.sku_id is not None and correction.sku_id not in sku_ids:
                raise AssetApplicabilityError
            if correction.asset_id not in asset_ids:
                raise AssetApplicabilityError
        elif correction.decision_type is CorrectionDecisionType.ASSET_RECLASSIFY:
            if correction.asset_id not in asset_ids:
                raise AssetApplicabilityError


def _revoked_correction_ids(corrections: Sequence[CorrectionView]) -> set[UUID]:
    by_id = {correction.id: correction for correction in corrections}
    revoked: set[UUID] = set()
    for correction in corrections:
        if correction.decision_type is not CorrectionDecisionType.CORRECTION_REVOKE:
            continue
        target = (
            by_id.get(correction.supersedes_id)
            if correction.supersedes_id is not None
            else None
        )
        if (
            target is None
            or target.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
            or _normalized_time(target.created_at) > _normalized_time(correction.created_at)
            or target.id in revoked
        ):
            raise AssetApplicabilityError
        revoked.add(target.id)
    return revoked


def _assignment(
    sku: SnapshotSkuView,
    asset: AssetView,
    mappings: dict[tuple[UUID, UUID, MappingSource], SourceAssetMappingView],
    corrections: Sequence[CorrectionView],
) -> EffectiveAssetAssignment:
    pair_manual = _latest(
        correction
        for correction in corrections
        if correction.decision_type in _MANUAL_ASSIGNMENTS
        and correction.asset_id == asset.id
        and correction.sku_id == sku.sku_id
    )
    wide_manual = _latest(
        correction
        for correction in corrections
        if correction.decision_type in _MANUAL_ASSIGNMENTS
        and correction.asset_id == asset.id
        and correction.sku_id is None
    )
    manual = pair_manual or wide_manual
    if manual is not None:
        included = manual.decision_type is CorrectionDecisionType.ASSET_INCLUDE
        return EffectiveAssetAssignment(
            sku.sku_id,
            asset.id,
            included,
            (
                AssetAssignmentSource.MANUAL_INCLUDE
                if included
                else AssetAssignmentSource.MANUAL_EXCLUDE
            ),
            manual.id,
        )

    reclassification = _latest(
        correction
        for correction in corrections
        if correction.decision_type is CorrectionDecisionType.ASSET_RECLASSIFY
        and correction.asset_id == asset.id
    )
    kind = asset.kind
    decision_id: UUID | None = None
    if reclassification is not None:
        if set(reclassification.payload) != {"kind"}:
            raise AssetApplicabilityError
        raw_kind = reclassification.payload["kind"]
        if not isinstance(raw_kind, str):
            raise AssetApplicabilityError
        try:
            kind = AssetKind(raw_kind)
        except (TypeError, ValueError):
            raise AssetApplicabilityError from None
        decision_id = reclassification.id
    explicit = mappings.get(
        (sku.sku_id, asset.id, MappingSource.MANIFEST_EXPLICIT)
    )
    if explicit is not None and explicit.is_effective_by_source:
        return EffectiveAssetAssignment(
            sku.sku_id,
            asset.id,
            True,
            AssetAssignmentSource.MANIFEST_EXPLICIT,
            decision_id,
        )
    if kind in _DEFAULT_KINDS:
        return EffectiveAssetAssignment(
            sku.sku_id,
            asset.id,
            True,
            AssetAssignmentSource.KIND_DEFAULT,
            decision_id,
        )
    return EffectiveAssetAssignment(
        sku.sku_id,
        asset.id,
        False,
        AssetAssignmentSource.UNASSIGNED_CANDIDATE,
        decision_id,
    )


def _latest(corrections: Iterable[CorrectionView]) -> CorrectionView | None:
    values = list(corrections)
    return max(values, key=_order_key) if values else None


def _order_key(correction: CorrectionView) -> tuple[datetime, bytes]:
    return _normalized_time(correction.created_at), correction.id.bytes


def _normalized_time(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
