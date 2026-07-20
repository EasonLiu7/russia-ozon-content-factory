from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.modules.catalog.canonicalization import (
    CatalogManifestError,
    canonicalize_manifest,
    canonicalize_source_url,
    sku_attribute_digest,
)
from app.modules.catalog.identity import (
    IdentityDecisionKind,
    ObservedSku,
    SkuIdentityDecision,
    SkuIdentityView,
    resolve_sku_identity,
)
from app.modules.catalog.models import (
    Asset,
    CaptureAttempt,
    CaptureSnapshot,
    SnapshotSku,
    SnapshotSkuAsset,
    Sku,
    SkuIdentityCandidate,
    SourceProduct,
)
from app.modules.catalog.repository import CatalogRepository
from app.modules.catalog.types import (
    AssetKind,
    CandidateStatus,
    CatalogErrorCode,
    CaptureOutcome,
    MappingSource,
    SkuLifecycleStatus,
    SnapshotStatus,
)
from app.modules.storage.models import UploadBatch, UploadItem


_LOWER_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_STABLE_FAILURE_CODES = {item.value for item in CatalogErrorCode}


@dataclass(frozen=True, slots=True)
class BeginCapture:
    source_platform: str
    supplier_product_id: str
    canonical_product_url: str
    captured_at: datetime
    collector_version: str
    submitted_manifest_digest: str
    upload_batch_id: UUID | None


@dataclass(frozen=True, slots=True)
class SnapshotResult:
    attempt_id: UUID
    snapshot_id: UUID
    reused: bool


class CatalogServiceError(RuntimeError):
    def __init__(self, code: CatalogErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class CatalogSnapshotService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    def begin_attempt(self, *, account_id: UUID, command: BeginCapture) -> UUID:
        if (
            command.source_platform != "1688"
            or not command.supplier_product_id
            or not command.collector_version
            or command.captured_at.tzinfo is None
            or not _LOWER_HEX_64.fullmatch(command.submitted_manifest_digest)
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        try:
            canonical_url = canonicalize_source_url(command.canonical_product_url)
        except CatalogManifestError as error:
            raise CatalogServiceError(error.code) from None

        with self._session_factory.begin() as session:
            repository = CatalogRepository(session)
            source = repository.source_product_by_identity(
                account_id=account_id,
                source_platform=command.source_platform,
                supplier_product_id=command.supplier_product_id,
            )
            if source is None:
                source = self._create_source_product(
                    session,
                    repository,
                    account_id=account_id,
                    source_platform=command.source_platform,
                    supplier_product_id=command.supplier_product_id,
                    canonical_product_url=canonical_url,
                )

            if command.upload_batch_id is not None:
                batch = repository.upload_batch_by_id(
                    account_id=account_id,
                    upload_batch_id=command.upload_batch_id,
                )
                if batch is None:
                    raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
                if (
                    batch.source_platform != command.source_platform
                    or batch.supplier_product_id != command.supplier_product_id
                ):
                    raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)

            attempt = CaptureAttempt(
                id=uuid4(),
                account_id=account_id,
                source_product_id=source.id,
                upload_batch_id=command.upload_batch_id,
                captured_at=command.captured_at,
                collector_version=command.collector_version,
                submitted_manifest_digest=command.submitted_manifest_digest,
                outcome=CaptureOutcome.PENDING,
            )
            session.add(attempt)
            session.flush()
            return attempt.id

    def persist_or_reuse_snapshot(
        self,
        *,
        account_id: UUID,
        attempt_id: UUID,
        manifest: Mapping[str, object],
    ) -> SnapshotResult:
        try:
            canonical = canonicalize_manifest(manifest)
        except CatalogManifestError as error:
            raise CatalogServiceError(error.code) from None

        with self._session_factory.begin() as session:
            repository = CatalogRepository(session)
            attempt = repository.attempt_by_id(
                account_id=account_id, attempt_id=attempt_id, for_update=True
            )
            if attempt is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            if attempt.outcome is not CaptureOutcome.PENDING:
                raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)
            source = repository.source_product_by_id(
                account_id=account_id,
                source_product_id=attempt.source_product_id,
            )
            if source is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            self._validate_manifest_scope(source, attempt, canonical.persisted, canonical.semantic_digest)

            existing = repository.snapshot_by_semantic_digest(
                account_id=account_id,
                source_product_id=source.id,
                semantic_digest=canonical.semantic_digest,
            )
            if existing is not None:
                if existing.status is not SnapshotStatus.CONFIRMED:
                    raise CatalogServiceError(CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT)
                return SnapshotResult(attempt.id, existing.id, True)
            if attempt.upload_batch_id is None:
                raise CatalogServiceError(CatalogErrorCode.UPLOAD_NOT_CONFIRMED)

            confirmed_upload = repository.confirmed_upload_items(
                account_id=account_id,
                upload_batch_id=attempt.upload_batch_id,
            )
            if confirmed_upload is None:
                raise CatalogServiceError(CatalogErrorCode.UPLOAD_NOT_CONFIRMED)
            batch, items = confirmed_upload
            if (
                batch.source_platform != source.source_platform
                or batch.supplier_product_id != source.supplier_product_id
            ):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            asset_specs = self._validated_asset_specs(canonical.persisted, items)

            try:
                with session.begin_nested():
                    snapshot = self._create_snapshot_graph(
                        session,
                        repository,
                        account_id=account_id,
                        source=source,
                        attempt=attempt,
                        batch=batch,
                        canonical_manifest=canonical.persisted,
                        semantic_digest=canonical.semantic_digest,
                        asset_specs=asset_specs,
                        items=items,
                    )
            except IntegrityError as error:
                if _constraint_name(error) != "uq_capture_snapshots_source_digest":
                    raise
                winner = repository.snapshot_by_semantic_digest(
                    account_id=account_id,
                    source_product_id=source.id,
                    semantic_digest=canonical.semantic_digest,
                )
                if winner is None or winner.status is not SnapshotStatus.CONFIRMED:
                    raise CatalogServiceError(CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT) from None
                return SnapshotResult(attempt.id, winner.id, True)
            return SnapshotResult(attempt.id, snapshot.id, False)

    def finish_attempt(
        self,
        *,
        account_id: UUID,
        attempt_id: UUID,
        outcome: CaptureOutcome,
        snapshot_id: UUID | None,
        failure_code: str | None,
    ) -> None:
        with self._session_factory.begin() as session:
            repository = CatalogRepository(session)
            attempt = repository.attempt_by_id(
                account_id=account_id, attempt_id=attempt_id, for_update=True
            )
            if attempt is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            if attempt.outcome is not CaptureOutcome.PENDING:
                raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)
            if outcome in (CaptureOutcome.CREATED_SNAPSHOT, CaptureOutcome.REUSED_SNAPSHOT):
                if snapshot_id is None or failure_code is not None:
                    raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
                snapshot = session.scalar(
                    select(CaptureSnapshot).where(
                        CaptureSnapshot.id == snapshot_id,
                        CaptureSnapshot.account_id == account_id,
                        CaptureSnapshot.source_product_id == attempt.source_product_id,
                        CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
                    )
                )
                if snapshot is None:
                    raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            elif outcome is CaptureOutcome.FAILED:
                if snapshot_id is not None or failure_code not in _STABLE_FAILURE_CODES:
                    raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            else:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            attempt.outcome = outcome
            attempt.snapshot_id = snapshot_id
            attempt.failure_code = failure_code
            attempt.completed_at = self._aware_now()

    def _create_source_product(
        self,
        session: Session,
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_platform: str,
        supplier_product_id: str,
        canonical_product_url: str,
    ) -> SourceProduct:
        source = SourceProduct(
            id=uuid4(),
            account_id=account_id,
            source_platform=source_platform,
            supplier_product_id=supplier_product_id,
            canonical_product_url=canonical_product_url,
        )
        try:
            with session.begin_nested():
                session.add(source)
                session.flush()
        except IntegrityError as error:
            if _constraint_name(error) != "uq_source_products_account_platform_supplier":
                raise
            winner = repository.source_product_by_identity(
                account_id=account_id,
                source_platform=source_platform,
                supplier_product_id=supplier_product_id,
            )
            if winner is None:
                raise
            return winner
        return source

    @staticmethod
    def _validate_manifest_scope(
        source: SourceProduct,
        attempt: CaptureAttempt,
        persisted: dict[str, object],
        semantic_digest: str,
    ) -> None:
        if attempt.submitted_manifest_digest != semantic_digest:
            raise CatalogServiceError(CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT)
        manifest_source = persisted.get("source")
        if not isinstance(manifest_source, dict) or (
            manifest_source.get("platform") != source.source_platform
            or manifest_source.get("supplier_product_id") != source.supplier_product_id
            or manifest_source.get("product_url") != source.canonical_product_url
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)

    @staticmethod
    def _validated_asset_specs(
        persisted: dict[str, object], items: list[UploadItem]
    ) -> dict[str, dict[str, object]]:
        raw_assets = persisted.get("assets")
        if not isinstance(raw_assets, list):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        specs = {
            str(spec["client_id"]): spec
            for spec in raw_assets
            if isinstance(spec, dict) and isinstance(spec.get("client_id"), str)
        }
        item_by_client = {item.client_id: item for item in items}
        if len(specs) != len(raw_assets) or set(specs) != set(item_by_client):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        for client_id, spec in specs.items():
            item = item_by_client[client_id]
            if (
                spec.get("filename") != item.original_filename
                or spec.get("sha256") != item.sha256_hex
                or spec.get("content_type") != item.content_type
                or spec.get("byte_size") != item.byte_size
            ):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        return specs

    def _create_snapshot_graph(
        self,
        session: Session,
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source: SourceProduct,
        attempt: CaptureAttempt,
        batch: UploadBatch,
        canonical_manifest: dict[str, object],
        semantic_digest: str,
        asset_specs: dict[str, dict[str, object]],
        items: list[UploadItem],
    ) -> CaptureSnapshot:
        snapshot = CaptureSnapshot(
            id=batch.snapshot_id,
            account_id=account_id,
            source_product_id=source.id,
            schema_version="1.1",
            semantic_digest=semantic_digest,
            manifest_json=canonical_manifest,
            status=SnapshotStatus.DRAFT,
            first_captured_at=attempt.captured_at,
        )
        session.add(snapshot)
        session.flush()

        assets: dict[str, Asset] = {}
        for item in items:
            spec = asset_specs[item.client_id]
            asset = Asset(
                id=uuid4(), account_id=account_id, snapshot_id=snapshot.id,
                upload_item_id=item.id, client_id=item.client_id,
                kind=AssetKind(str(spec["kind"])), object_key=item.object_key,
                sha256_hex=item.sha256_hex, content_type=item.content_type,
                byte_size=item.byte_size,
                width_px=_optional_int(spec.get("width_px")),
                height_px=_optional_int(spec.get("height_px")),
                source_url_canonical=_optional_str(spec.get("source_url")),
            )
            session.add(asset)
            assets[item.client_id] = asset

        raw_skus = canonical_manifest.get("skus")
        if not isinstance(raw_skus, list):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        existing_skus = repository.skus_for_product(
            account_id=account_id,
            source_product_id=source.id,
            for_update=True,
        )
        latest_digests = repository.snapshot_sku_attribute_digests_for_product(
            account_id=account_id,
            source_product_id=source.id,
        )
        sku_by_id = {sku.id: sku for sku in existing_skus}
        identity_views = [
            _identity_view(sku, latest_digests.get(sku.id)) for sku in existing_skus
        ]
        used_sku_ids: set[UUID] = set()
        for raw_sku in raw_skus:
            if not isinstance(raw_sku, dict):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            attributes = raw_sku.get("attributes")
            if not isinstance(attributes, list):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            attributes_digest = sku_attribute_digest(attributes)
            observed = ObservedSku(
                supplier_sku_id=_optional_str(raw_sku.get("supplier_sku_id")),
                attributes=_attribute_pairs(attributes),
                attributes_digest=attributes_digest,
            )
            decision = resolve_sku_identity(observed, identity_views)
            sku = self._stable_sku(
                session,
                repository,
                account_id=account_id,
                source_product_id=source.id,
                snapshot_id=snapshot.id,
                observed=observed,
                decision=decision,
                sku_by_id=sku_by_id,
            )
            if sku.id in used_sku_ids:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            used_sku_ids.add(sku.id)
            if sku.id not in sku_by_id:
                if sku.last_seen_snapshot_id != snapshot.id:
                    existing_skus.append(sku)
                sku_by_id[sku.id] = sku
                identity_views.append(_identity_view(sku, attributes_digest))
            self._create_identity_candidates(
                session,
                repository,
                account_id=account_id,
                source_product_id=source.id,
                snapshot_id=snapshot.id,
                candidate_sku=sku,
                decision=decision,
                sku_by_id=sku_by_id,
                attributes_digest=attributes_digest,
            )
            snapshot_sku = SnapshotSku(
                id=uuid4(), account_id=account_id, source_product_id=source.id,
                snapshot_id=snapshot.id, sku_id=sku.id,
                supplier_sku_id_observed=_optional_str(raw_sku.get("supplier_sku_id")),
                supplier_sku_name_zh=_optional_str(raw_sku.get("supplier_sku_name_zh")),
                attributes_json=attributes,
                attributes_digest=attributes_digest,
                price_cny=_optional_decimal(raw_sku.get("price_cny")),
                minimum_order_quantity=_optional_decimal(
                    raw_sku.get("minimum_order_quantity")
                ),
                source_position=None,
            )
            session.add(snapshot_sku)
            for client_id in raw_sku.get("asset_client_ids", []):
                if not isinstance(client_id, str) or client_id not in assets:
                    raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
                session.add(
                    SnapshotSkuAsset(
                        account_id=account_id, snapshot_id=snapshot.id,
                        snapshot_sku_id=snapshot_sku.id, asset_id=assets[client_id].id,
                        mapping_source=MappingSource.MANIFEST_EXPLICIT,
                        confidence=Decimal("1.0000"), evidence_json={},
                        is_effective_by_source=True,
                    )
                )
        session.flush()
        for sku in existing_skus:
            if sku.lifecycle_status is SkuLifecycleStatus.RETIRED_CONFIRMED:
                continue
            last_seen_snapshot_id: UUID | None
            if sku.id in used_sku_ids:
                new_status = (
                    SkuLifecycleStatus.REVIEW_REQUIRED
                    if sku.identity_needs_review
                    else SkuLifecycleStatus.ACTIVE
                )
                last_seen_snapshot_id = snapshot.id
            elif sku.lifecycle_status in (
                SkuLifecycleStatus.ACTIVE,
                SkuLifecycleStatus.REVIEW_REQUIRED,
            ):
                new_status = SkuLifecycleStatus.MISSING_LATEST
                last_seen_snapshot_id = sku.last_seen_snapshot_id
            else:
                continue
            repository.update_sku_lifecycle(
                account_id=account_id,
                source_product_id=source.id,
                sku_id=sku.id,
                expected_row_version=sku.row_version,
                new_status=new_status,
                last_seen_snapshot_id=last_seen_snapshot_id,
            )
        session.flush()
        snapshot.status = SnapshotStatus.CONFIRMED
        snapshot.confirmed_at = self._aware_now()
        session.flush()
        return snapshot

    @staticmethod
    def _stable_sku(
        session: Session,
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        observed: ObservedSku,
        decision: SkuIdentityDecision,
        sku_by_id: dict[UUID, Sku],
    ) -> Sku:
        if decision.kind is IdentityDecisionKind.REUSE_EXACT:
            if decision.existing_sku_id is None:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            existing = sku_by_id.get(decision.existing_sku_id)
            if existing is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            return existing

        supplier_sku_id = (
            None
            if decision.kind is IdentityDecisionKind.RETIRED_REAPPEARANCE
            else observed.supplier_sku_id
        )
        if supplier_sku_id is None:
            existing = repository.sku_by_attribute_digest(
                account_id=account_id,
                source_product_id=source_product_id,
                attributes_digest=observed.attributes_digest,
                for_update=True,
            )
            expected_constraint = "uq_skus_source_identity"
        else:
            existing = repository.sku_by_supplier_id(
                account_id=account_id,
                source_product_id=source_product_id,
                supplier_sku_id=supplier_sku_id,
                for_update=True,
            )
            expected_constraint = "ux_skus_account_source_supplier"
        if existing is not None:
            return existing
        lifecycle = (
            SkuLifecycleStatus.REVIEW_REQUIRED
            if decision.needs_review
            else SkuLifecycleStatus.ACTIVE
        )
        sku = Sku(
            id=uuid4(), account_id=account_id, source_product_id=source_product_id,
            supplier_sku_id=supplier_sku_id, identity_kind=decision.identity_kind,
            identity_value=decision.identity_value,
            identity_needs_review=decision.needs_review,
            lifecycle_status=lifecycle, last_seen_snapshot_id=snapshot_id, row_version=1,
        )
        try:
            with session.begin_nested():
                session.add(sku)
                session.flush()
        except IntegrityError as error:
            if _constraint_name(error) != expected_constraint:
                raise
            winner = (
                repository.sku_by_supplier_id(
                    account_id=account_id,
                    source_product_id=source_product_id,
                    supplier_sku_id=supplier_sku_id,
                    for_update=True,
                )
                if supplier_sku_id is not None
                else repository.sku_by_attribute_digest(
                    account_id=account_id,
                    source_product_id=source_product_id,
                    attributes_digest=observed.attributes_digest,
                    for_update=True,
                )
            )
            if winner is None:
                raise
            return winner
        return sku

    @staticmethod
    def _create_identity_candidates(
        session: Session,
        repository: CatalogRepository,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        candidate_sku: Sku,
        decision: SkuIdentityDecision,
        sku_by_id: dict[UUID, Sku],
        attributes_digest: str,
    ) -> None:
        if decision.kind not in (
            IdentityDecisionKind.CREATE_WITH_CANDIDATE,
            IdentityDecisionKind.RETIRED_REAPPEARANCE,
        ):
            return
        reason = (
            "RETIRED_SKU_REAPPEARED"
            if decision.kind is IdentityDecisionKind.RETIRED_REAPPEARANCE
            else "SUPPLIER_SKU_ID_CHANGED_EXACT_ATTRIBUTES"
        )
        for existing_sku_id in decision.candidate_existing_sku_ids:
            existing = sku_by_id.get(existing_sku_id)
            if (
                existing is None
                or existing.id == candidate_sku.id
                or existing.account_id != account_id
                or existing.source_product_id != source_product_id
            ):
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            current = repository.identity_candidate_for_snapshot_pair(
                account_id=account_id,
                source_product_id=source_product_id,
                snapshot_id=snapshot_id,
                candidate_sku_id=candidate_sku.id,
                existing_sku_id=existing.id,
            )
            if current is not None:
                continue
            session.add(
                SkuIdentityCandidate(
                    id=uuid4(),
                    account_id=account_id,
                    source_product_id=source_product_id,
                    snapshot_id=snapshot_id,
                    candidate_sku_id=candidate_sku.id,
                    existing_sku_id=existing.id,
                    reason=reason,
                    confidence=Decimal("1.0000"),
                    evidence_json={
                        "attributes_digest": attributes_digest,
                        "observed_supplier_sku_id_present": True,
                        "reason": reason,
                    },
                    status=CandidateStatus.PENDING,
                )
            )

    def _aware_now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        return value


def _constraint_name(error: IntegrityError) -> str | None:
    diagnostic = getattr(error.orig, "diag", None)
    value = getattr(diagnostic, "constraint_name", None)
    return value if isinstance(value, str) else None


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _optional_decimal(value: object) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


def _identity_view(sku: Sku, latest_digest: str | None) -> SkuIdentityView:
    return SkuIdentityView(
        id=sku.id,
        supplier_sku_id=sku.supplier_sku_id,
        identity_kind=sku.identity_kind,
        identity_value=sku.identity_value,
        identity_needs_review=sku.identity_needs_review,
        lifecycle_status=sku.lifecycle_status,
        latest_attributes_digest=latest_digest,
    )


def _attribute_pairs(attributes: list[object]) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for attribute in attributes:
        if not isinstance(attribute, dict):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        name = attribute.get("name_zh")
        value = attribute.get("value_zh")
        if not isinstance(name, str) or not isinstance(value, str):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        pairs.append((name, value))
    return tuple(pairs)
