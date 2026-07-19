from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import time
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.storage.s3 import (
    S3_OPERATION_MAX_BUDGET_SECONDS,
    ObjectNotFound,
    StorageUnavailable,
)
from app.modules.storage.service import transition_batch_status, transition_item_status
from app.modules.storage.types import ObjectStorage

MAX_CLEANUP_BATCH_SIZE = 100
MAX_CLEANUP_ATTEMPTS = 3
CLEANUP_RETRY_BASE_SECONDS = 0.25
CLEANUP_CLAIM_LEASE_SECONDS = 300
_MAX_TOTAL_STORAGE_WAIT_SECONDS = (
    MAX_CLEANUP_ATTEMPTS * S3_OPERATION_MAX_BUDGET_SECONDS
    + CLEANUP_RETRY_BASE_SECONDS
    + CLEANUP_RETRY_BASE_SECONDS * 2
)
assert _MAX_TOTAL_STORAGE_WAIT_SECONDS < CLEANUP_CLAIM_LEASE_SECONDS

_TEMPORARY_FAILURE_CODE = "STORAGE_TEMPORARILY_UNAVAILABLE"
_UNEXPECTED_FAILURE_CODE = "STORAGE_CLEANUP_FAILED"
_CLEANABLE_ITEM_STATUSES = (
    UploadItemStatus.PENDING,
    UploadItemStatus.UPLOADED,
    UploadItemStatus.EXPIRED,
    UploadItemStatus.FAILED_INTEGRITY,
)
_BATCHES_EXPIRED_BY_CLEANUP = (
    UploadBatchStatus.OPEN,
    UploadBatchStatus.PARTIALLY_UPLOADED,
    UploadBatchStatus.READY_TO_CONFIRM,
)


@dataclass(frozen=True, slots=True)
class CleanupCandidate:
    item_id: UUID
    batch_id: UUID
    object_key: str
    claim_token: UUID


@dataclass(frozen=True, slots=True)
class CleanupRunResult:
    selected: int
    cleaned: int
    failed: int
    exhausted: int
    result_write_failed: int


class UploadCleanupService:
    """Run one bounded exact-key pass with expiring claims and fenced results."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        storage: ObjectStorage,
        audit_service: AuditService | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage
        self._audit = audit_service or AuditService()
        self._sleeper = sleeper

    def run_once(
        self,
        *,
        batch_size: int = MAX_CLEANUP_BATCH_SIZE,
        now: datetime | None = None,
        request_id: str | None = None,
    ) -> CleanupRunResult:
        if not 1 <= batch_size <= MAX_CLEANUP_BATCH_SIZE:
            raise ValueError(f"batch_size must be between 1 and {MAX_CLEANUP_BATCH_SIZE}")
        effective_now = now or datetime.now(UTC)
        effective_request_id = request_id or f"storage-cleanup-{uuid4()}"
        candidates = self._reserve_candidates(
            now=effective_now,
            limit=batch_size,
            request_id=effective_request_id,
        )

        cleaned = 0
        failed = 0
        exhausted = 0
        result_write_failed = 0
        for candidate in candidates:
            try:
                candidate_cleaned, candidate_exhausted = self._cleanup_candidate(
                    candidate, request_id=effective_request_id
                )
            except Exception:
                failed += 1
                result_write_failed += 1
                continue
            cleaned += int(candidate_cleaned)
            failed += int(not candidate_cleaned)
            exhausted += int(candidate_exhausted)
        return CleanupRunResult(
            selected=len(candidates),
            cleaned=cleaned,
            failed=failed,
            exhausted=exhausted,
            result_write_failed=result_write_failed,
        )

    def _reserve_candidates(
        self,
        *,
        now: datetime,
        limit: int,
        request_id: str,
    ) -> list[CleanupCandidate]:
        lease_cutoff = now - timedelta(seconds=CLEANUP_CLAIM_LEASE_SECONDS)
        with self._session_factory.begin() as session:
            reclaimable_claim = and_(
                UploadItem.status == UploadItemStatus.CLEANUP_PENDING,
                or_(
                    UploadItem.cleanup_claimed_at.is_(None),
                    UploadItem.cleanup_claimed_at <= lease_cutoff,
                ),
            )
            eligible_item = or_(
                UploadItem.status.in_(_CLEANABLE_ITEM_STATUSES), reclaimable_claim
            )
            eligible_batch = exists(
                select(UploadItem.id).where(
                    UploadItem.batch_id == UploadBatch.id,
                    eligible_item,
                    UploadItem.cleanup_attempts < MAX_CLEANUP_ATTEMPTS,
                )
            )
            batch_statement = (
                select(UploadBatch)
                .where(
                    UploadBatch.cleanup_after < now,
                    UploadBatch.status != UploadBatchStatus.CONFIRMED,
                    eligible_batch,
                )
                .order_by(UploadBatch.cleanup_after, UploadBatch.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            batches = list(session.scalars(batch_statement).all())
            items: list[UploadItem] = []
            selected_ids: set[UUID] = set()
            selected_batch_ids: set[UUID] = set()
            fair_share = max(1, limit // max(1, len(batches)))
            for batch in batches:
                remaining = limit - len(items)
                if remaining <= 0:
                    break
                item_statement = (
                    select(UploadItem)
                    .where(
                        UploadItem.batch_id == batch.id,
                        eligible_item,
                        UploadItem.cleanup_attempts < MAX_CLEANUP_ATTEMPTS,
                    )
                    .order_by(UploadItem.id)
                    .limit(min(fair_share, remaining))
                    .with_for_update(skip_locked=True)
                )
                batch_items = list(session.scalars(item_statement).all())
                if not batch_items:
                    continue
                items.extend(batch_items)
                selected_ids.update(item.id for item in batch_items)
                selected_batch_ids.add(batch.id)

            for batch in batches:
                remaining = limit - len(items)
                if remaining <= 0:
                    break
                item_statement = (
                    select(UploadItem)
                    .where(
                        UploadItem.batch_id == batch.id,
                        eligible_item,
                        UploadItem.cleanup_attempts < MAX_CLEANUP_ATTEMPTS,
                        UploadItem.id.not_in(selected_ids),
                    )
                    .order_by(UploadItem.id)
                    .limit(remaining)
                    .with_for_update(skip_locked=True)
                )
                batch_items = list(session.scalars(item_statement).all())
                items.extend(batch_items)
                selected_ids.update(item.id for item in batch_items)
                if batch_items:
                    selected_batch_ids.add(batch.id)

            for batch in batches:
                if batch.id not in selected_batch_ids:
                    continue
                if batch.status in _BATCHES_EXPIRED_BY_CLEANUP:
                    self._expire_batch(batch, session=session, request_id=request_id)

            candidates: list[CleanupCandidate] = []
            for item in items:
                if item.status is not UploadItemStatus.CLEANUP_PENDING:
                    transition_item_status(item, UploadItemStatus.CLEANUP_PENDING)
                claim_token = uuid4()
                item.cleanup_claimed_at = now
                item.cleanup_claim_token = claim_token
                candidates.append(
                    CleanupCandidate(item.id, item.batch_id, item.object_key, claim_token)
                )
            return candidates

    def _expire_batch(
        self, batch: UploadBatch, *, session: Session, request_id: str
    ) -> None:
        previous = batch.status
        before = {"status": previous.value, "confirmed": batch.confirmed_at is not None}
        if not transition_batch_status(batch, UploadBatchStatus.EXPIRED):
            return
        after = {"status": batch.status.value, "confirmed": batch.confirmed_at is not None}
        self._audit.append(
            session,
            AuditEventDraft(
                actor_id=None,
                action="storage.upload_batch.status_changed",
                entity_type="upload_batch",
                entity_id=str(batch.id),
                request_id=request_id,
                before=before,
                after=after,
                context={"from_status": previous.value, "to_status": batch.status.value},
            ),
        )

    def _cleanup_candidate(
        self, candidate: CleanupCandidate, *, request_id: str
    ) -> tuple[bool, bool]:
        while True:
            try:
                self._storage.delete_unconfirmed(object_key=candidate.object_key)
            except ObjectNotFound:
                return self._record_success(candidate, request_id=request_id), False
            except Exception as error:
                failure_code = (
                    _TEMPORARY_FAILURE_CODE
                    if isinstance(error, StorageUnavailable)
                    else _UNEXPECTED_FAILURE_CODE
                )
                failure = self._record_failure(
                    candidate,
                    failure_code=failure_code,
                    request_id=request_id,
                )
                if failure is None:
                    return False, False
                exhausted, attempts = failure
                if exhausted:
                    return False, True
                self._sleeper(CLEANUP_RETRY_BASE_SECONDS * (2 ** (attempts - 1)))
            else:
                return self._record_success(candidate, request_id=request_id), False

    def _record_success(self, candidate: CleanupCandidate, *, request_id: str) -> bool:
        with self._session_factory.begin() as session:
            item = self._locked_claimed_item(session, candidate)
            if item is None:
                return False
            before = self._audit_state(item)
            transition_item_status(item, UploadItemStatus.CLEANED)
            item.failure_code = None
            item.cleanup_claimed_at = None
            item.cleanup_claim_token = None
            after = self._audit_state(item)
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=None,
                    action="storage.upload_item.cleaned",
                    entity_type="upload_item",
                    entity_id=str(item.id),
                    request_id=request_id,
                    before=before,
                    after=after,
                    context={
                        "batch_id": str(candidate.batch_id),
                        "cleanup_attempts": item.cleanup_attempts,
                        "failure_code": None,
                    },
                ),
            )
            return True

    def _record_failure(
        self,
        candidate: CleanupCandidate,
        *,
        failure_code: str,
        request_id: str,
    ) -> tuple[bool, int] | None:
        with self._session_factory.begin() as session:
            item = self._locked_claimed_item(session, candidate)
            if item is None:
                return None
            before = self._audit_state(item)
            item.cleanup_attempts += 1
            item.failure_code = failure_code
            exhausted = item.cleanup_attempts >= MAX_CLEANUP_ATTEMPTS
            if exhausted:
                item.cleanup_claimed_at = None
                item.cleanup_claim_token = None
                after = self._audit_state(item)
                self._audit.append(
                    session,
                    AuditEventDraft(
                        actor_id=None,
                        action="storage.upload_item.cleanup_exhausted",
                        entity_type="upload_item",
                        entity_id=str(item.id),
                        request_id=request_id,
                        before=before,
                        after=after,
                        context={
                            "batch_id": str(candidate.batch_id),
                            "cleanup_attempts": item.cleanup_attempts,
                            "failure_code": failure_code,
                        },
                    ),
                )
            return exhausted, item.cleanup_attempts

    @staticmethod
    def _locked_claimed_item(session: Session, candidate: CleanupCandidate) -> UploadItem | None:
        batch = session.scalar(
            select(UploadBatch)
            .where(UploadBatch.id == candidate.batch_id)
            .with_for_update()
        )
        if batch is None:
            return None
        statement = (
            select(UploadItem)
            .where(
                UploadItem.id == candidate.item_id,
                UploadItem.status == UploadItemStatus.CLEANUP_PENDING,
                UploadItem.cleanup_claim_token == candidate.claim_token,
                UploadItem.cleanup_attempts < MAX_CLEANUP_ATTEMPTS,
            )
            .with_for_update()
        )
        return session.scalar(statement)

    @staticmethod
    def _audit_state(item: UploadItem) -> dict[str, object]:
        return {
            "status": item.status.value,
            "cleanup_attempts": item.cleanup_attempts,
            "failure_code": item.failure_code,
        }
