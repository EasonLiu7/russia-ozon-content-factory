from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, desc, false, func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.core.pagination import KeysetCursor
from app.modules.catalog.models import CaptureSnapshot
from app.modules.imports.enums import ImportErrorCode, ImportJobStatus, OutboxStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob, ImportJobTransition
from app.modules.imports.state_machine import ensure_transition_allowed


@dataclass(frozen=True, slots=True)
class ImportListRow:
    id: UUID
    status: ImportJobStatus
    manifest_json: object
    snapshot_id: UUID | None
    source_product_id: UUID | None
    retry_count: int
    next_retry_at: datetime | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime


class ImportRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def job_by_id(
        self, *, account_id: UUID, job_id: UUID, for_update: bool
    ) -> ImportJob | None:
        statement = select(ImportJob).where(
            ImportJob.account_id == account_id,
            ImportJob.id == job_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def job_by_idempotency_key(
        self, *, account_id: UUID, idempotency_key: str, for_update: bool
    ) -> ImportJob | None:
        statement = select(ImportJob).where(
            ImportJob.account_id == account_id,
            ImportJob.idempotency_key == idempotency_key,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def list_jobs_page(
        self,
        *,
        account_id: UUID,
        limit: int,
        cursor: KeysetCursor | None,
        status: ImportJobStatus | None,
    ) -> list[ImportListRow]:
        statement = (
            select(ImportJob, CaptureSnapshot.source_product_id)
            .outerjoin(
                CaptureSnapshot,
                and_(
                    CaptureSnapshot.account_id == ImportJob.account_id,
                    CaptureSnapshot.id == ImportJob.snapshot_id,
                ),
            )
            .where(ImportJob.account_id == account_id)
        )
        if status is not None:
            statement = statement.where(ImportJob.status == status)
        if cursor is not None:
            statement = statement.where(
                or_(
                    ImportJob.created_at < cursor.created_at,
                    and_(
                        ImportJob.created_at == cursor.created_at,
                        ImportJob.id < cursor.id,
                    ),
                )
            )
        statement = statement.order_by(
            desc(ImportJob.created_at),
            desc(ImportJob.id),
        ).limit(limit + 1)
        return [
            ImportListRow(
                id=job.id,
                status=job.status,
                manifest_json=job.manifest_json,
                snapshot_id=job.snapshot_id,
                source_product_id=source_product_id,
                retry_count=job.attempt_count,
                next_retry_at=job.next_retry_at,
                error_code=job.last_error_code,
                created_at=job.created_at,
                updated_at=job.updated_at,
            )
            for job, source_product_id in self._session.execute(statement).all()
        ]

    def latest_failure_request_ids(
        self,
        *,
        account_id: UUID,
        jobs: list[tuple[UUID, ImportJobStatus]],
    ) -> dict[UUID, str]:
        failed_pairs = [
            (job_id, status)
            for job_id, status in jobs
            if status
            in (ImportJobStatus.FAILED_RETRYABLE, ImportJobStatus.FAILED_BLOCKED)
        ]
        ranked = (
            select(
                ImportJobTransition.import_job_id.label("import_job_id"),
                ImportJobTransition.request_id.label("request_id"),
                func.row_number()
                .over(
                    partition_by=ImportJobTransition.import_job_id,
                    order_by=(
                        desc(ImportJobTransition.created_at),
                        desc(ImportJobTransition.id),
                    ),
                )
                .label("position"),
            )
            .where(ImportJobTransition.account_id == account_id)
            .where(
                tuple_(
                    ImportJobTransition.import_job_id,
                    ImportJobTransition.to_status,
                ).in_(failed_pairs)
                if failed_pairs
                else false()
            )
            .subquery()
        )
        statement = select(ranked.c.import_job_id, ranked.c.request_id).where(
            ranked.c.position == 1
        )
        return dict(self._session.execute(statement).tuples().all())

    def append_transition(
        self,
        *,
        job: ImportJob,
        target: ImportJobStatus,
        reason_code: str,
        request_id: str,
        now: datetime,
    ) -> ImportJobTransition:
        ensure_transition_allowed(job.status, target)
        transition = ImportJobTransition(
            account_id=job.account_id,
            import_job_id=job.id,
            from_status=job.status,
            to_status=target,
            reason_code=reason_code,
            attempt_number=job.attempt_count,
            request_id=request_id,
            created_at=now,
        )
        job.status = target
        job.row_version += 1
        job.updated_at = now
        self._session.add(transition)
        return transition

    def add_dispatch(
        self,
        *,
        job: ImportJob,
        generation: int,
        task_id: str,
        now: datetime,
    ) -> ImportDispatchOutbox:
        dispatch = ImportDispatchOutbox(
            account_id=job.account_id,
            import_job_id=job.id,
            dispatch_generation=generation,
            task_id=task_id,
            created_at=now,
            next_attempt_at=now,
        )
        self._session.add(dispatch)
        return dispatch

    def claim_due_dispatches(
        self, *, now: datetime, lease_duration: timedelta, limit: int
    ) -> list[ImportDispatchOutbox]:
        if limit < 1:
            return []
        if lease_duration <= timedelta(0):
            raise ValueError("lease_duration must be positive")

        statement = (
            select(ImportDispatchOutbox)
            .where(
                or_(
                    and_(
                        ImportDispatchOutbox.status == OutboxStatus.PENDING,
                        ImportDispatchOutbox.next_attempt_at <= now,
                    ),
                    and_(
                        ImportDispatchOutbox.status == OutboxStatus.CLAIMED,
                        ImportDispatchOutbox.lease_until < now,
                    ),
                )
            )
            .order_by(ImportDispatchOutbox.created_at, ImportDispatchOutbox.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        dispatches = list(self._session.scalars(statement))
        for dispatch in dispatches:
            dispatch.attempt_count += 1
            dispatch.status = OutboxStatus.CLAIMED
            dispatch.claim_token = uuid4()
            dispatch.claimed_at = now
            dispatch.lease_until = now + lease_duration
        return dispatches

    def mark_dispatch_sent(
        self, *, dispatch_id: UUID, claim_token: UUID, now: datetime
    ) -> bool:
        dispatch = self._claimed_dispatch_for_update(
            dispatch_id=dispatch_id, claim_token=claim_token, now=now
        )
        if dispatch is None:
            return False
        dispatch.status = OutboxStatus.SENT
        dispatch.claim_token = None
        dispatch.lease_until = None
        dispatch.sent_at = now
        return True

    def release_dispatch(
        self,
        *,
        dispatch_id: UUID,
        claim_token: UUID,
        now: datetime,
        error_code: ImportErrorCode,
        next_attempt_at: datetime | None = None,
    ) -> bool:
        if not isinstance(error_code, ImportErrorCode):
            raise ValueError("error_code must be an ImportErrorCode")
        dispatch = self._claimed_dispatch_for_update(
            dispatch_id=dispatch_id, claim_token=claim_token, now=now
        )
        if dispatch is None:
            return False
        dispatch.status = OutboxStatus.PENDING
        dispatch.claim_token = None
        dispatch.lease_until = None
        dispatch.last_error_code = error_code.value
        dispatch.next_attempt_at = next_attempt_at or now
        return True

    def _claimed_dispatch_for_update(
        self, *, dispatch_id: UUID, claim_token: UUID, now: datetime
    ) -> ImportDispatchOutbox | None:
        statement = (
            select(ImportDispatchOutbox)
            .where(
                ImportDispatchOutbox.id == dispatch_id,
                ImportDispatchOutbox.status == OutboxStatus.CLAIMED,
                ImportDispatchOutbox.claim_token == claim_token,
                ImportDispatchOutbox.lease_until >= now,
            )
            .with_for_update()
        )
        return self._session.scalar(statement)
