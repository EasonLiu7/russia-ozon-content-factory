from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.modules.catalog.types import SkuIdentityKind, SkuLifecycleStatus


class IdentityDecisionKind(StrEnum):
    REUSE_EXACT = "REUSE_EXACT"
    CREATE_NEW = "CREATE_NEW"
    CREATE_WITH_CANDIDATE = "CREATE_WITH_CANDIDATE"
    RETIRED_REAPPEARANCE = "RETIRED_REAPPEARANCE"


@dataclass(frozen=True, slots=True)
class ObservedSku:
    supplier_sku_id: str | None
    attributes: tuple[tuple[str, str], ...]
    attributes_digest: str


@dataclass(frozen=True, slots=True)
class SkuIdentityView:
    id: UUID
    supplier_sku_id: str | None
    identity_kind: SkuIdentityKind
    identity_value: str
    identity_needs_review: bool
    lifecycle_status: SkuLifecycleStatus
    latest_attributes_digest: str | None = None


@dataclass(frozen=True, slots=True)
class SkuIdentityDecision:
    kind: IdentityDecisionKind
    identity_kind: SkuIdentityKind
    identity_value: str
    existing_sku_id: UUID | None
    candidate_existing_sku_ids: tuple[UUID, ...]
    needs_review: bool


def resolve_sku_identity(
    observed: ObservedSku, existing: Sequence[SkuIdentityView]
) -> SkuIdentityDecision:
    if observed.supplier_sku_id is not None:
        supplier_matches = [
            sku for sku in existing if sku.supplier_sku_id == observed.supplier_sku_id
        ]
        reusable = next(
            (
                sku
                for sku in supplier_matches
                if sku.lifecycle_status is not SkuLifecycleStatus.RETIRED_CONFIRMED
            ),
            None,
        )
        if reusable is not None:
            return _reuse(reusable)
        retired_ids = _sorted_ids(
            sku
            for sku in supplier_matches
            if sku.lifecycle_status is SkuLifecycleStatus.RETIRED_CONFIRMED
        )
        if retired_ids:
            return SkuIdentityDecision(
                kind=IdentityDecisionKind.RETIRED_REAPPEARANCE,
                identity_kind=SkuIdentityKind.ATTRIBUTE_DIGEST,
                identity_value=observed.attributes_digest,
                existing_sku_id=None,
                candidate_existing_sku_ids=retired_ids,
                needs_review=True,
            )
    else:
        temporary = next(
            (
                sku
                for sku in existing
                if sku.supplier_sku_id is None
                and sku.identity_kind is SkuIdentityKind.ATTRIBUTE_DIGEST
                and sku.identity_value == observed.attributes_digest
                and sku.lifecycle_status is not SkuLifecycleStatus.RETIRED_CONFIRMED
            ),
            None,
        )
        if temporary is not None:
            return _reuse(temporary)

    if observed.supplier_sku_id is not None:
        candidate_ids = _sorted_ids(
            sku
            for sku in existing
            if sku.lifecycle_status is not SkuLifecycleStatus.RETIRED_CONFIRMED
            and sku.latest_attributes_digest == observed.attributes_digest
        )
        if candidate_ids:
            return SkuIdentityDecision(
                kind=IdentityDecisionKind.CREATE_WITH_CANDIDATE,
                identity_kind=SkuIdentityKind.SUPPLIER_ID,
                identity_value=observed.supplier_sku_id,
                existing_sku_id=None,
                candidate_existing_sku_ids=candidate_ids,
                needs_review=True,
            )

    supplier_sku_id = observed.supplier_sku_id
    has_supplier_id = supplier_sku_id is not None
    return SkuIdentityDecision(
        kind=IdentityDecisionKind.CREATE_NEW,
        identity_kind=(
            SkuIdentityKind.SUPPLIER_ID
            if has_supplier_id
            else SkuIdentityKind.ATTRIBUTE_DIGEST
        ),
        identity_value=(
            supplier_sku_id if supplier_sku_id is not None else observed.attributes_digest
        ),
        existing_sku_id=None,
        candidate_existing_sku_ids=(),
        needs_review=not has_supplier_id,
    )


def _reuse(sku: SkuIdentityView) -> SkuIdentityDecision:
    return SkuIdentityDecision(
        kind=IdentityDecisionKind.REUSE_EXACT,
        identity_kind=sku.identity_kind,
        identity_value=sku.identity_value,
        existing_sku_id=sku.id,
        candidate_existing_sku_ids=(),
        needs_review=sku.identity_needs_review,
    )


def _sorted_ids(skus: Iterable[SkuIdentityView]) -> tuple[UUID, ...]:
    return tuple(sorted((sku.id for sku in skus), key=lambda value: value.bytes))
