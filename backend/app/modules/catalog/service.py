from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService, canonical_digest
from app.modules.catalog.applicability import (
    AssetApplicabilityError,
    AssetView,
    CorrectionView,
    SnapshotSkuView,
    SourceAssetMappingView,
    compute_effective_asset_assignments,
)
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
    CatalogCorrection,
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
    CorrectionDecisionType,
    SkuLifecycleStatus,
    SnapshotStatus,
)
from app.modules.storage.models import UploadBatch, UploadItem


_LOWER_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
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


@dataclass(frozen=True, slots=True)
class AppendCorrection:
    source_product_id: UUID
    snapshot_id: UUID
    decision_type: CorrectionDecisionType
    sku_id: UUID | None
    asset_id: UUID | None
    related_sku_id: UUID | None
    payload: Mapping[str, object]
    reason: str
    supersedes_id: UUID | None
    expected_row_version: int | None = None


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

    def get_or_begin_attempt(self, *, account_id: UUID, command: BeginCapture) -> UUID:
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

            if command.upload_batch_id is None:
                return self._begin_attempt(
                    session,
                    account_id=account_id,
                    source_product_id=source.id,
                    command=command,
                )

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

            existing = repository.attempt_by_upload_batch(
                account_id=account_id,
                upload_batch_id=command.upload_batch_id,
                for_update=True,
            )
            if existing is not None:
                self._require_matching_attempt(
                    existing,
                    account_id=account_id,
                    source_product_id=source.id,
                    command=command,
                )
                return existing.id

            try:
                with session.begin_nested():
                    return self._begin_attempt(
                        session,
                        account_id=account_id,
                        source_product_id=source.id,
                        command=command,
                    )
            except IntegrityError as error:
                if _constraint_name(error) != "uq_capture_attempts_upload_batch_id":
                    raise
                winner = repository.attempt_by_upload_batch(
                    account_id=account_id,
                    upload_batch_id=command.upload_batch_id,
                    for_update=True,
                )
                if winner is None:
                    raise
                self._require_matching_attempt(
                    winner,
                    account_id=account_id,
                    source_product_id=source.id,
                    command=command,
                )
                return winner.id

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

            confirmed_upload = None
            asset_specs = None
            if attempt.upload_batch_id is not None:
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

            existing = repository.snapshot_by_semantic_digest(
                account_id=account_id,
                source_product_id=source.id,
                semantic_digest=canonical.semantic_digest,
            )
            if existing is not None:
                if existing.status is not SnapshotStatus.CONFIRMED:
                    raise CatalogServiceError(CatalogErrorCode.SEMANTIC_DIGEST_CONFLICT)
                return SnapshotResult(attempt.id, existing.id, True)
            if confirmed_upload is None or asset_specs is None:
                raise CatalogServiceError(CatalogErrorCode.UPLOAD_NOT_CONFIRMED)
            batch, items = confirmed_upload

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
            self._finish_pending_attempt(
                session,
                attempt,
                account_id=account_id,
                outcome=outcome,
                snapshot_id=snapshot_id,
                failure_code=failure_code,
            )

    def finish_attempt_idempotently(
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
                account_id=account_id,
                attempt_id=attempt_id,
                for_update=True,
            )
            if attempt is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            if attempt.outcome is CaptureOutcome.PENDING:
                self._finish_pending_attempt(
                    session,
                    attempt,
                    account_id=account_id,
                    outcome=outcome,
                    snapshot_id=snapshot_id,
                    failure_code=failure_code,
                )
                return
            if (
                attempt.account_id == account_id
                and attempt.outcome is outcome
                and attempt.snapshot_id == snapshot_id
                and attempt.failure_code == failure_code
            ):
                return
            raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)

    @staticmethod
    def _require_matching_attempt(
        attempt: CaptureAttempt,
        *,
        account_id: UUID,
        source_product_id: UUID,
        command: BeginCapture,
    ) -> None:
        if (
            attempt.account_id != account_id
            or attempt.source_product_id != source_product_id
            or attempt.upload_batch_id != command.upload_batch_id
            or not _same_utc_instant(attempt.captured_at, command.captured_at)
            or attempt.collector_version != command.collector_version
            or attempt.submitted_manifest_digest != command.submitted_manifest_digest
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)

    @staticmethod
    def _begin_attempt(
        session: Session,
        *,
        account_id: UUID,
        source_product_id: UUID,
        command: BeginCapture,
    ) -> UUID:
        attempt = CaptureAttempt(
            id=uuid4(),
            account_id=account_id,
            source_product_id=source_product_id,
            upload_batch_id=command.upload_batch_id,
            captured_at=command.captured_at,
            collector_version=command.collector_version,
            submitted_manifest_digest=command.submitted_manifest_digest,
            outcome=CaptureOutcome.PENDING,
        )
        session.add(attempt)
        session.flush()
        return attempt.id

    def _finish_pending_attempt(
        self,
        session: Session,
        attempt: CaptureAttempt,
        *,
        account_id: UUID,
        outcome: CaptureOutcome,
        snapshot_id: UUID | None,
        failure_code: str | None,
    ) -> None:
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
            expected_constraints = {"uq_skus_source_identity"}
        else:
            existing = repository.sku_by_supplier_id(
                account_id=account_id,
                source_product_id=source_product_id,
                supplier_sku_id=supplier_sku_id,
                for_update=True,
            )
            expected_constraints = {
                "uq_skus_source_identity",
                "ux_skus_account_source_supplier",
            }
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
            if _constraint_name(error) not in expected_constraints:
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


class CatalogCorrectionService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        audit_service: AuditService | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._audit = audit_service or AuditService()
        self._clock = clock or (lambda: datetime.now(UTC))

    def append(
        self,
        *,
        account_id: UUID,
        actor_account_id: UUID,
        request_id: str,
        command: AppendCorrection,
    ) -> CatalogCorrection:
        if actor_account_id != account_id:
            raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
        payload = dict(command.payload)
        self._validate_contract(command, payload, request_id)
        stored_payload = payload
        now = self._clock()
        if now.tzinfo is None:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)

        with self._session_factory.begin() as session:
            repository = CatalogRepository(session)
            source = repository.source_product_by_id(
                account_id=account_id,
                source_product_id=command.source_product_id,
                for_update=True,
            )
            snapshot = repository.snapshot_by_id(
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
                for_update=True,
            )
            if source is None or snapshot is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            if snapshot.status is not SnapshotStatus.CONFIRMED:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)

            sku = self._scoped_sku(repository, account_id, command, command.sku_id)
            related_sku = self._scoped_sku(
                repository, account_id, command, command.related_sku_id
            )
            asset = (
                repository.asset_by_id(
                    account_id=account_id,
                    snapshot_id=command.snapshot_id,
                    asset_id=command.asset_id,
                    for_update=True,
                )
                if command.asset_id is not None
                else None
            )
            if command.asset_id is not None and asset is None:
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)

            snapshot_skus = repository.snapshot_skus_for_snapshot(
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
            )
            if (
                command.decision_type in (
                    CorrectionDecisionType.ASSET_INCLUDE,
                    CorrectionDecisionType.ASSET_EXCLUDE,
                )
                and sku is not None
                and sku.id not in {item.sku_id for item in snapshot_skus}
            ):
                raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
            assets = repository.assets_for_snapshot(
                account_id=account_id, snapshot_id=command.snapshot_id
            )
            mappings = repository.source_mappings_for_snapshot(
                account_id=account_id, snapshot_id=command.snapshot_id
            )
            existing = repository.corrections_for_snapshot(
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
            )
            is_sqlite = session.get_bind().dialect.name == "sqlite"
            event_order = (
                repository.next_sqlite_correction_event_order()
                if is_sqlite
                else max((item.event_order for item in existing), default=0) + 1
            )
            superseded = self._validate_supersedes(
                repository,
                account_id=account_id,
                command=command,
                new_event_order=event_order,
            )
            mapping_before: dict[str, object] | None = None
            mapping_after: dict[str, object] | None = None
            status_before: dict[str, object] | None = None
            status_after: dict[str, object] | None = None
            if command.decision_type in {
                CorrectionDecisionType.SKU_MAPPING_CONFIRM,
                CorrectionDecisionType.SKU_MAPPING_REJECT,
            }:
                assert command.sku_id is not None and command.related_sku_id is not None
                candidate = repository.identity_candidate_for_snapshot_pair(
                    account_id=account_id,
                    source_product_id=command.source_product_id,
                    snapshot_id=command.snapshot_id,
                    candidate_sku_id=command.sku_id,
                    existing_sku_id=command.related_sku_id,
                    for_update=True,
                )
                if candidate is None:
                    raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
                product_corrections = repository.corrections_for_product(
                    account_id=account_id, source_product_id=command.source_product_id
                )
                active_edges = self._active_mapping_edges(product_corrections)
                mapping_before = self._mapping_audit_descriptor(candidate, active_edges)
                target_status = (
                    CandidateStatus.CONFIRMED_SAME
                    if command.decision_type is CorrectionDecisionType.SKU_MAPPING_CONFIRM
                    else CandidateStatus.CONFIRMED_DIFFERENT
                )
                if command.decision_type is CorrectionDecisionType.SKU_MAPPING_CONFIRM:
                    self._validate_mapping_edge(
                        candidate_sku_id=candidate.candidate_sku_id,
                        existing_sku_id=candidate.existing_sku_id,
                        active_edges=active_edges,
                    )
                repository.update_identity_candidate_decision(
                    candidate_id=candidate.id,
                    expected_status=CandidateStatus.PENDING,
                    new_status=target_status,
                    decided_by_account_id=actor_account_id,
                    decided_at=now,
                )
                after_edges = [*active_edges]
                if target_status is CandidateStatus.CONFIRMED_SAME:
                    after_edges.append(
                        (candidate.candidate_sku_id, candidate.existing_sku_id)
                    )
                mapping_after = self._mapping_audit_descriptor(
                    candidate, after_edges, status=target_status
                )
            elif (
                command.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
                and superseded is not None
                and superseded.decision_type
                in {
                    CorrectionDecisionType.SKU_MAPPING_CONFIRM,
                    CorrectionDecisionType.SKU_MAPPING_REJECT,
                }
            ):
                assert superseded.sku_id is not None and superseded.related_sku_id is not None
                candidate = repository.identity_candidate_for_snapshot_pair(
                    account_id=account_id,
                    source_product_id=superseded.source_product_id,
                    snapshot_id=superseded.snapshot_id,
                    candidate_sku_id=superseded.sku_id,
                    existing_sku_id=superseded.related_sku_id,
                    for_update=True,
                )
                if candidate is None:
                    raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
                product_corrections = repository.corrections_for_product(
                    account_id=account_id, source_product_id=command.source_product_id
                )
                active_edges = self._active_mapping_edges(product_corrections)
                mapping_before = self._mapping_audit_descriptor(candidate, active_edges)
                expected_status = (
                    CandidateStatus.CONFIRMED_SAME
                    if superseded.decision_type is CorrectionDecisionType.SKU_MAPPING_CONFIRM
                    else CandidateStatus.CONFIRMED_DIFFERENT
                )
                repository.update_identity_candidate_decision(
                    candidate_id=candidate.id,
                    expected_status=expected_status,
                    new_status=CandidateStatus.PENDING,
                    decided_by_account_id=None,
                    decided_at=None,
                )
                mapping_after = self._mapping_audit_descriptor(
                    candidate,
                    [
                        edge
                        for edge in active_edges
                        if edge != (candidate.candidate_sku_id, candidate.existing_sku_id)
                    ],
                    status=CandidateStatus.PENDING,
                )
            elif command.decision_type is CorrectionDecisionType.SKU_STATUS_CHANGE:
                assert sku is not None and command.expected_row_version is not None
                status_before = self._sku_state_audit_descriptor(sku)
                sku = repository.update_sku_lifecycle(
                    account_id=account_id,
                    source_product_id=command.source_product_id,
                    sku_id=sku.id,
                    expected_row_version=command.expected_row_version,
                    new_status=SkuLifecycleStatus(str(payload["status"])),
                    last_seen_snapshot_id=sku.last_seen_snapshot_id,
                )
                stored_payload = {
                    "status": payload["status"],
                    "previous_status": status_before["status"],
                    "applied_row_version": sku.row_version,
                }
                status_after = self._sku_state_audit_descriptor(sku)
            elif (
                command.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
                and superseded is not None
                and superseded.decision_type is CorrectionDecisionType.SKU_STATUS_CHANGE
            ):
                assert superseded.sku_id is not None
                status_sku = self._scoped_sku(
                    repository, account_id, command, superseded.sku_id
                )
                assert status_sku is not None
                product_corrections = repository.corrections_for_product(
                    account_id=account_id, source_product_id=command.source_product_id
                )
                chain_baseline, chain_status_corrections = (
                    self._current_status_chain_segment(
                        product_corrections, status_sku.id
                    )
                )
                active_status_corrections = self._active_status_corrections(
                    chain_status_corrections, product_corrections
                )
                chain_owner_version = self._latest_status_chain_applied_row_version(
                    product_corrections, status_sku.id
                )
                status_before = self._sku_state_audit_descriptor(status_sku)
                restored_status = self._effective_status_after_revoke(
                    all_status_corrections=chain_status_corrections,
                    active_status_corrections=active_status_corrections,
                    target_id=superseded.id,
                    baseline_status=chain_baseline,
                )
                if (
                    active_status_corrections
                    and active_status_corrections[-1].id == superseded.id
                    and status_sku.row_version == chain_owner_version
                    and restored_status is not status_sku.lifecycle_status
                ):
                    status_sku = repository.update_sku_lifecycle(
                        account_id=account_id,
                        source_product_id=command.source_product_id,
                        sku_id=status_sku.id,
                        expected_row_version=status_sku.row_version,
                        new_status=restored_status,
                        last_seen_snapshot_id=status_sku.last_seen_snapshot_id,
                    )
                    stored_payload = {
                        "previous_status": status_before["status"],
                        "applied_row_version": status_sku.row_version,
                    }
                status_after = self._sku_state_audit_descriptor(status_sku)
            correction_id = uuid4()
            view = CorrectionView(
                id=correction_id,
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
                decision_type=command.decision_type,
                sku_id=sku.id if sku is not None else None,
                asset_id=asset.id if asset is not None else None,
                related_sku_id=related_sku.id if related_sku is not None else None,
                payload=stored_payload,
                supersedes_id=superseded.id if superseded is not None else None,
                event_order=event_order,
                created_at=None,
            )
            asset_audit_target = self._asset_audit_target(view, superseded)
            before_state = mapping_before or status_before or (
                self._asset_applicability_audit_descriptor(
                    account_id=account_id,
                    source_product_id=command.source_product_id,
                    snapshot_id=command.snapshot_id,
                    snapshot_skus=snapshot_skus,
                    assets=assets,
                    mappings=mappings,
                    corrections=existing,
                    target=asset_audit_target,
                )
                if asset_audit_target is not None
                else self._projection(
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
                snapshot_skus=snapshot_skus,
                assets=assets,
                mappings=mappings,
                corrections=existing,
                )
            )
            after_corrections: list[CatalogCorrection | CorrectionView] = [
                *existing,
                view,
            ]
            after_state = mapping_after or status_after or (
                self._asset_applicability_audit_descriptor(
                    account_id=account_id,
                    source_product_id=command.source_product_id,
                    snapshot_id=command.snapshot_id,
                    snapshot_skus=snapshot_skus,
                    assets=assets,
                    mappings=mappings,
                    corrections=after_corrections,
                    target=asset_audit_target,
                )
                if asset_audit_target is not None
                else self._projection(
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
                snapshot_skus=snapshot_skus,
                assets=assets,
                mappings=mappings,
                corrections=after_corrections,
                )
            )
            correction = CatalogCorrection(
                id=correction_id,
                account_id=account_id,
                source_product_id=command.source_product_id,
                snapshot_id=command.snapshot_id,
                decision_type=command.decision_type,
                sku_id=view.sku_id,
                asset_id=view.asset_id,
                related_sku_id=view.related_sku_id,
                payload_json=stored_payload,
                reason=command.reason,
                supersedes_id=view.supersedes_id,
                actor_account_id=actor_account_id,
                request_id=request_id,
                before_digest=canonical_digest(before_state),
                after_digest=canonical_digest(after_state),
            )
            if is_sqlite:
                correction.event_order = event_order
            session.add(correction)
            session.flush()
            context = {
                "decision_type": command.decision_type.value,
                "source_product_id": str(command.source_product_id),
                "snapshot_id": str(command.snapshot_id),
                "sku_id": str(view.sku_id) if view.sku_id is not None else None,
                "asset_id": str(view.asset_id) if view.asset_id is not None else None,
                "related_sku_id": (
                    str(view.related_sku_id) if view.related_sku_id is not None else None
                ),
                "supersedes_id": (
                    str(view.supersedes_id) if view.supersedes_id is not None else None
                ),
            }
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_account_id,
                    action="catalog.correction.appended",
                    entity_type="catalog_correction",
                    entity_id=str(correction.id),
                    request_id=request_id,
                    before=before_state,
                    after=after_state,
                    context=context,
                ),
            )
            session.flush()
            session.expunge(correction)
            return correction

    @staticmethod
    def _validate_contract(
        command: AppendCorrection, payload: dict[str, object], request_id: str
    ) -> None:
        if (
            not isinstance(command.reason, str)
            or not command.reason.strip()
            or _REQUEST_ID.fullmatch(request_id) is None
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        empty_payload = command.decision_type in {
            CorrectionDecisionType.ASSET_INCLUDE,
            CorrectionDecisionType.ASSET_EXCLUDE,
            CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            CorrectionDecisionType.SKU_MAPPING_REJECT,
            CorrectionDecisionType.CORRECTION_REVOKE,
        }
        if empty_payload and payload:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        if command.decision_type is CorrectionDecisionType.ASSET_RECLASSIFY:
            if set(payload) != {"kind"} or payload["kind"] not in {
                item.value for item in AssetKind
            }:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        if command.decision_type is CorrectionDecisionType.SKU_STATUS_CHANGE:
            if set(payload) != {"status"} or payload["status"] not in {
                item.value for item in SkuLifecycleStatus
            }:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            if (
                not isinstance(command.expected_row_version, int)
                or isinstance(command.expected_row_version, bool)
                or command.expected_row_version < 0
            ):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        elif command.expected_row_version is not None:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        CatalogCorrectionService._validate_target(command)

    @staticmethod
    def _validate_target(command: AppendCorrection) -> None:
        decision = command.decision_type
        valid = False
        if decision in (
            CorrectionDecisionType.ASSET_INCLUDE,
            CorrectionDecisionType.ASSET_EXCLUDE,
        ):
            valid = (
                command.asset_id is not None
                and command.related_sku_id is None
                and command.supersedes_id is None
            )
        elif decision is CorrectionDecisionType.ASSET_RECLASSIFY:
            valid = (
                command.asset_id is not None
                and command.sku_id is None
                and command.related_sku_id is None
                and command.supersedes_id is None
            )
        elif decision in (
            CorrectionDecisionType.SKU_MAPPING_CONFIRM,
            CorrectionDecisionType.SKU_MAPPING_REJECT,
        ):
            valid = (
                command.sku_id is not None
                and command.related_sku_id is not None
                and command.sku_id != command.related_sku_id
                and command.asset_id is None
                and command.supersedes_id is None
            )
        elif decision is CorrectionDecisionType.SKU_STATUS_CHANGE:
            valid = (
                command.sku_id is not None
                and command.asset_id is None
                and command.related_sku_id is None
                and command.supersedes_id is None
            )
        elif decision is CorrectionDecisionType.CORRECTION_REVOKE:
            valid = (
                command.supersedes_id is not None
                and command.sku_id is None
                and command.asset_id is None
                and command.related_sku_id is None
            )
        if not valid:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)

    @staticmethod
    def _scoped_sku(
        repository: CatalogRepository,
        account_id: UUID,
        command: AppendCorrection,
        sku_id: UUID | None,
    ) -> Sku | None:
        if sku_id is None:
            return None
        sku = repository.sku_by_id(
            account_id=account_id,
            source_product_id=command.source_product_id,
            sku_id=sku_id,
            for_update=True,
        )
        if sku is None:
            raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
        return sku

    @staticmethod
    def _validate_supersedes(
        repository: CatalogRepository,
        *,
        account_id: UUID,
        command: AppendCorrection,
        new_event_order: int,
    ) -> CatalogCorrection | None:
        if command.supersedes_id is None:
            return None
        target = repository.correction_by_id(
            account_id=account_id,
            source_product_id=command.source_product_id,
            snapshot_id=command.snapshot_id,
            correction_id=command.supersedes_id,
            for_update=True,
        )
        if target is None:
            raise CatalogServiceError(CatalogErrorCode.ACCOUNT_SCOPE_MISMATCH)
        if (
            target.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
            or target.event_order >= new_event_order
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        if repository.revocation_for_correction(
            account_id=account_id,
            source_product_id=command.source_product_id,
            snapshot_id=command.snapshot_id,
            correction_id=target.id,
        ) is not None:
            raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)
        return target

    @staticmethod
    def _active_mapping_edges(
        corrections: Sequence[CatalogCorrection],
    ) -> list[tuple[UUID, UUID]]:
        revoked_ids = {
            correction.supersedes_id
            for correction in corrections
            if correction.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
        }
        return [
            (correction.sku_id, correction.related_sku_id)
            for correction in corrections
            if (
                correction.decision_type is CorrectionDecisionType.SKU_MAPPING_CONFIRM
                and correction.id not in revoked_ids
                and correction.sku_id is not None
                and correction.related_sku_id is not None
            )
        ]

    @staticmethod
    def _validate_mapping_edge(
        *,
        candidate_sku_id: UUID,
        existing_sku_id: UUID,
        active_edges: Sequence[tuple[UUID, UUID]],
    ) -> None:
        if candidate_sku_id == existing_sku_id or any(
            source == candidate_sku_id for source, _ in active_edges
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        reachable = {existing_sku_id}
        while True:
            expanded = reachable | {
                destination
                for source, destination in active_edges
                if source in reachable
            }
            if candidate_sku_id in expanded:
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            if expanded == reachable:
                return
            reachable = expanded

    @staticmethod
    def _mapping_audit_descriptor(
        candidate: SkuIdentityCandidate,
        active_edges: Sequence[tuple[UUID, UUID]],
        *,
        status: CandidateStatus | None = None,
    ) -> dict[str, object]:
        candidate_status = status or candidate.status
        edge = (candidate.candidate_sku_id, candidate.existing_sku_id)
        return {
            "version": 1,
            "kind": "sku_mapping_candidate",
            "candidate": {
                "candidate_sku_id": str(candidate.candidate_sku_id),
                "existing_sku_id": str(candidate.existing_sku_id),
                "status": candidate_status.value,
            },
            "effective_edge": (
                {
                    "candidate_sku_id": str(candidate.candidate_sku_id),
                    "existing_sku_id": str(candidate.existing_sku_id),
                }
                if edge in active_edges
                else None
            ),
        }

    @staticmethod
    def _sku_state_audit_descriptor(sku: Sku) -> dict[str, object]:
        return {
            "version": 1,
            "kind": "sku_lifecycle_state",
            "sku": {
                "id": str(sku.id),
                "supplier_sku_id": sku.supplier_sku_id,
                "identity_kind": sku.identity_kind.value,
                "identity_value": sku.identity_value,
            },
            "status": sku.lifecycle_status.value,
            "row_version": sku.row_version,
        }

    @staticmethod
    def _status_corrections_for_sku(
        corrections: Sequence[CatalogCorrection], sku_id: UUID
    ) -> list[CatalogCorrection]:
        return [
            correction
            for correction in corrections
            if (
                correction.decision_type is CorrectionDecisionType.SKU_STATUS_CHANGE
                and correction.sku_id == sku_id
            )
        ]

    @staticmethod
    def _active_status_corrections(
        status_corrections: Sequence[CatalogCorrection],
        corrections: Sequence[CatalogCorrection],
    ) -> list[CatalogCorrection]:
        revoked_ids = {
            correction.supersedes_id
            for correction in corrections
            if correction.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
        }
        return [
            correction for correction in status_corrections if correction.id not in revoked_ids
        ]

    @staticmethod
    def _status_correction_evidence(
        correction: CatalogCorrection,
    ) -> tuple[SkuLifecycleStatus, int]:
        payload = correction.payload_json
        status = payload.get("previous_status")
        applied_row_version = payload.get("applied_row_version")
        if (
            not isinstance(status, str)
            or not isinstance(applied_row_version, int)
            or isinstance(applied_row_version, bool)
            or applied_row_version < 1
        ):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        try:
            return SkuLifecycleStatus(status), applied_row_version
        except ValueError:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID) from None

    @classmethod
    def _latest_status_chain_applied_row_version(
        cls,
        corrections: Sequence[CatalogCorrection],
        sku_id: UUID,
    ) -> int:
        status_correction_ids = {
            correction.id
            for correction in corrections
            if (
                correction.decision_type is CorrectionDecisionType.SKU_STATUS_CHANGE
                and correction.sku_id == sku_id
            )
        }
        latest_version: int | None = None
        for correction in corrections:
            is_status_change = correction.id in status_correction_ids
            is_status_revoke = (
                correction.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
                and correction.supersedes_id in status_correction_ids
            )
            if not (is_status_change or is_status_revoke):
                continue
            applied_row_version = correction.payload_json.get("applied_row_version")
            if applied_row_version is None and is_status_revoke:
                continue
            if (
                not isinstance(applied_row_version, int)
                or isinstance(applied_row_version, bool)
                or applied_row_version < 1
            ):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            latest_version = applied_row_version
        if latest_version is None:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        return latest_version

    @classmethod
    def _current_status_chain_segment(
        cls,
        corrections: Sequence[CatalogCorrection],
        sku_id: UUID,
    ) -> tuple[SkuLifecycleStatus, list[CatalogCorrection]]:
        status_correction_ids = {
            correction.id
            for correction in corrections
            if (
                correction.decision_type is CorrectionDecisionType.SKU_STATUS_CHANGE
                and correction.sku_id == sku_id
            )
        }
        baseline_status: SkuLifecycleStatus | None = None
        segment: list[CatalogCorrection] = []
        last_applied_version: int | None = None
        for correction in corrections:
            if correction.id in status_correction_ids:
                previous_status, applied_version = cls._status_correction_evidence(
                    correction
                )
                if (
                    last_applied_version is None
                    or applied_version != last_applied_version + 1
                ):
                    baseline_status = previous_status
                    segment = []
                segment.append(correction)
                last_applied_version = applied_version
                continue
            if not (
                correction.decision_type is CorrectionDecisionType.CORRECTION_REVOKE
                and correction.supersedes_id in status_correction_ids
            ):
                continue
            revoke_applied_version = correction.payload_json.get("applied_row_version")
            if revoke_applied_version is None:
                continue
            if (
                not isinstance(revoke_applied_version, int)
                or isinstance(revoke_applied_version, bool)
                or revoke_applied_version < 1
                or last_applied_version is None
                or revoke_applied_version != last_applied_version + 1
            ):
                raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
            last_applied_version = revoke_applied_version
        if baseline_status is None or not segment:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        return baseline_status, segment

    @classmethod
    def _effective_status_after_revoke(
        cls,
        *,
        all_status_corrections: Sequence[CatalogCorrection],
        active_status_corrections: Sequence[CatalogCorrection],
        target_id: UUID,
        baseline_status: SkuLifecycleStatus,
    ) -> SkuLifecycleStatus:
        if not all_status_corrections:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        remaining = [
            correction
            for correction in active_status_corrections
            if correction.id != target_id
        ]
        if not remaining:
            return baseline_status
        payload_status = remaining[-1].payload_json.get("status")
        if not isinstance(payload_status, str):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        try:
            return SkuLifecycleStatus(payload_status)
        except ValueError:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID) from None

    @staticmethod
    def _projection(
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        snapshot_skus: list[SnapshotSku],
        assets: list[Asset],
        mappings: list[SnapshotSkuAsset],
        corrections: Sequence[CatalogCorrection | CorrectionView],
    ) -> list[dict[str, object]]:
        snapshot_sku_by_id = {item.id: item for item in snapshot_skus}
        if any(item.snapshot_sku_id not in snapshot_sku_by_id for item in mappings):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        correction_views = [
            item if isinstance(item, CorrectionView) else _correction_view(item)
            for item in corrections
        ]
        try:
            assignments = compute_effective_asset_assignments(
                snapshot_skus=[
                    SnapshotSkuView(account_id, source_product_id, snapshot_id, item.sku_id)
                    for item in snapshot_skus
                ],
                assets=[
                    AssetView(account_id, source_product_id, snapshot_id, item.id, item.kind)
                    for item in assets
                ],
                source_mappings=[
                    SourceAssetMappingView(
                        account_id,
                        source_product_id,
                        snapshot_id,
                        snapshot_sku_by_id[item.snapshot_sku_id].sku_id,
                        item.asset_id,
                        item.mapping_source,
                        item.is_effective_by_source,
                    )
                    for item in mappings
                ],
                corrections=correction_views,
            )
        except AssetApplicabilityError:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID) from None
        return [
            {
                "sku_id": str(item.sku_id),
                "asset_id": str(item.asset_id),
                "effective": item.effective,
                "source": item.source.value,
                "decision_id": (
                    str(item.decision_id) if item.decision_id is not None else None
                ),
            }
            for item in assignments
        ]

    @staticmethod
    def _asset_audit_target(
        view: CorrectionView, superseded: CatalogCorrection | None
    ) -> dict[str, str | None] | None:
        asset_decisions = {
            CorrectionDecisionType.ASSET_INCLUDE,
            CorrectionDecisionType.ASSET_EXCLUDE,
            CorrectionDecisionType.ASSET_RECLASSIFY,
        }
        target = superseded if view.decision_type is CorrectionDecisionType.CORRECTION_REVOKE else view
        if target is None or target.decision_type not in asset_decisions:
            return None
        return {
            "decision_type": target.decision_type.value,
            "asset_id": str(target.asset_id) if target.asset_id is not None else None,
            "sku_id": str(target.sku_id) if target.sku_id is not None else None,
        }

    @classmethod
    def _asset_applicability_audit_descriptor(
        cls,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        snapshot_skus: list[SnapshotSku],
        assets: list[Asset],
        mappings: list[SnapshotSkuAsset],
        corrections: Sequence[CatalogCorrection | CorrectionView],
        target: dict[str, str | None],
    ) -> dict[str, object]:
        snapshot_sku_by_id = {item.id: item for item in snapshot_skus}
        if any(item.snapshot_sku_id not in snapshot_sku_by_id for item in mappings):
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID)
        correction_views = [
            item if isinstance(item, CorrectionView) else _correction_view(item)
            for item in corrections
        ]
        try:
            assignments = compute_effective_asset_assignments(
                snapshot_skus=[
                    SnapshotSkuView(account_id, source_product_id, snapshot_id, item.sku_id)
                    for item in snapshot_skus
                ],
                assets=[
                    AssetView(account_id, source_product_id, snapshot_id, item.id, item.kind)
                    for item in assets
                ],
                source_mappings=[
                    SourceAssetMappingView(
                        account_id,
                        source_product_id,
                        snapshot_id,
                        snapshot_sku_by_id[item.snapshot_sku_id].sku_id,
                        item.asset_id,
                        item.mapping_source,
                        item.is_effective_by_source,
                    )
                    for item in mappings
                ],
                corrections=correction_views,
            )
        except AssetApplicabilityError:
            raise CatalogServiceError(CatalogErrorCode.CONTRACT_INVALID) from None

        digest = hashlib.sha256()
        target_digest = hashlib.sha256()
        effective_pair_count = 0
        target_pair_count = 0
        target_effective_pair_count = 0
        for item in assignments:
            row = {
                "asset_id": str(item.asset_id),
                "decision_id": str(item.decision_id) if item.decision_id else None,
                "effective": item.effective,
                "sku_id": str(item.sku_id),
                "source": item.source.value,
            }
            encoded = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
            digest.update(encoded)
            digest.update(b"\n")
            if item.effective:
                effective_pair_count += 1
            if str(item.asset_id) == target["asset_id"] and (
                target["sku_id"] is None or str(item.sku_id) == target["sku_id"]
            ):
                target_pair_count += 1
                target_digest.update(encoded)
                target_digest.update(b"\n")
                if item.effective:
                    target_effective_pair_count += 1
        return {
            "version": 1,
            "kind": "asset_applicability",
            "scope": {
                "source_product_id": str(source_product_id),
                "snapshot_id": str(snapshot_id),
            },
            "decision_target": target,
            "pair_count": len(assignments),
            "effective_pair_count": effective_pair_count,
            "effective_digest": digest.hexdigest(),
            "target_pair_count": target_pair_count,
            "target_effective_pair_count": target_effective_pair_count,
            "target_effective_digest": target_digest.hexdigest(),
        }


def _constraint_name(error: IntegrityError) -> str | None:
    diagnostic = getattr(error.orig, "diag", None)
    value = getattr(diagnostic, "constraint_name", None)
    return value if isinstance(value, str) else None


def _same_utc_instant(left: datetime, right: datetime) -> bool:
    normalized_left = left.replace(tzinfo=UTC) if left.tzinfo is None else left.astimezone(UTC)
    normalized_right = right.replace(tzinfo=UTC) if right.tzinfo is None else right.astimezone(UTC)
    return normalized_left == normalized_right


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


def _correction_view(correction: CatalogCorrection) -> CorrectionView:
    return CorrectionView(
        id=correction.id,
        account_id=correction.account_id,
        source_product_id=correction.source_product_id,
        snapshot_id=correction.snapshot_id,
        decision_type=correction.decision_type,
        sku_id=correction.sku_id,
        asset_id=correction.asset_id,
        related_sku_id=correction.related_sku_id,
        payload=dict(correction.payload_json),
        supersedes_id=correction.supersedes_id,
        event_order=correction.event_order,
        created_at=correction.created_at,
    )
