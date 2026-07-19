from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import time
from collections.abc import Callable
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.storage.s3 import ObjectNotFound, StorageUnavailable
from app.modules.storage.types import ObjectStorage

MAX_CLEANUP_BATCH_SIZE = 100
MAX_CLEANUP_ATTEMPTS = 3
CLEANUP_RETRY_BASE_SECONDS = 0.25
_TEMPORARY_FAILURE_CODE = "STORAGE_TEMPORARILY_UNAVAILABLE"
_UNEXPECTED_FAILURE_CODE = "STORAGE_CLEANUP_FAILED"


@dataclass(frozen=True, slots=True)
class CleanupCandidate:
    item_id: UUID
    batch_id: UUID
    object_key: str


@dataclass(frozen=True, slots=True)
class CleanupRunResult:
    selected: int
    cleaned: int
    failed: int
    exhausted: int


class UploadCleanupService:
    """Run one bounded, exact-key cleanup pass without holding locks during S3 calls."""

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
        candidates = self._reserve_candidates(now=effective_now, limit=batch_size)

        cleaned = 0
        failed = 0
        exhausted = 0
        for candidate in candidates:
            candidate_cleaned, candidate_exhausted = self._cleanup_candidate(
                candidate, request_id=effective_request_id
            )
            cleaned += int(candidate_cleaned)
            failed += int(not candidate_cleaned)
            exhausted += int(candidate_exhausted)

        return CleanupRunResult(
            selected=len(candidates),
            cleaned=cleaned,
            failed=failed,
            exhausted=exhausted,
        )

    def _reserve_candidates(self, *, now: datetime, limit: int) -> list[CleanupCandidate]:
        with self._session_factory.begin() as session:
            statement = (
                select(UploadItem)
                .join(UploadItem.batch)
                .where(
                    UploadBatch.cleanup_after < now,
                    UploadBatch.status != UploadBatchStatus.CONFIRMED,
                    UploadItem.status.not_in(
                        (
                            UploadItemStatus.CONFIRMED,
                            UploadItemStatus.CLEANUP_PENDING,
                            UploadItemStatus.CLEANED,
                        )
                    ),
                    UploadItem.cleanup_attempts < MAX_CLEANUP_ATTEMPTS,
                )
                .order_by(UploadBatch.cleanup_after, UploadItem.created_at, UploadItem.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            items = list(session.scalars(statement).all())
            candidates: list[CleanupCandidate] = []
            for item in items:
                item.status = UploadItemStatus.CLEANUP_PENDING
                candidates.append(
                    CleanupCandidate(
                        item_id=item.id,
                        batch_id=item.batch_id,
                        object_key=item.object_key,
                    )
                )
            return candidates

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
                exhausted = self._record_failure(
                    candidate,
                    failure_code=failure_code,
                    request_id=request_id,
                )
                if exhausted is None:
                    return False, False
                if exhausted:
                    return False, True
                attempts = self._cleanup_attempts(candidate.item_id)
                self._sleeper(CLEANUP_RETRY_BASE_SECONDS * (2 ** (attempts - 1)))
            else:
                return self._record_success(candidate, request_id=request_id), False

    def _record_success(self, candidate: CleanupCandidate, *, request_id: str) -> bool:
        with self._session_factory.begin() as session:
            item = self._locked_pending_item(session, candidate.item_id)
            if item is None:
                return False
            before = self._audit_state(item)
            item.status = UploadItemStatus.CLEANED
            item.failure_code = None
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
    ) -> bool | None:
        with self._session_factory.begin() as session:
            item = self._locked_pending_item(session, candidate.item_id)
            if item is None:
                return None
            before = self._audit_state(item)
            item.cleanup_attempts += 1
            item.failure_code = failure_code
            exhausted = item.cleanup_attempts >= MAX_CLEANUP_ATTEMPTS
            if exhausted:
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
            return exhausted

    def _cleanup_attempts(self, item_id: UUID) -> int:
        with self._session_factory() as session:
            attempts = session.scalar(
                select(UploadItem.cleanup_attempts).where(UploadItem.id == item_id)
            )
        if attempts is None:
            return MAX_CLEANUP_ATTEMPTS
        return attempts

    @staticmethod
    def _locked_pending_item(session: Session, item_id: UUID) -> UploadItem | None:
        statement = (
            select(UploadItem)
            .where(
                UploadItem.id == item_id,
                UploadItem.status == UploadItemStatus.CLEANUP_PENDING,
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
