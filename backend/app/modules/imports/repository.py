from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob, ImportJobTransition
from app.modules.imports.state_machine import ensure_transition_allowed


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
