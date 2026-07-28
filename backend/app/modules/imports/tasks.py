from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from datetime import timedelta
from math import ceil
from typing import Protocol
from uuid import UUID

from celery import Task, shared_task  # type: ignore[import-untyped]
from celery.signals import worker_process_init, worker_process_shutdown  # type: ignore[import-untyped]
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.container import AppContainer, build_container
from app.core.database import create_engine_from_settings, create_session_factory
from app.modules.audit.service import AuditService
from app.modules.catalog.service import CatalogSnapshotService
from app.modules.imports.enums import ImportErrorCode
from app.modules.imports.repository import ImportRepository
from app.modules.imports.service import (
    ImportLeaseHeld,
    ImportLeaseLost,
    ImportNotFound,
    ImportPreclaimDatabaseUnavailable,
    ImportPostclaimDatabaseUnavailable,
    ImportRecoveryExhausted,
    ImportService,
)
from app.modules.storage.repository import UploadBatchRepository
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID
from app.modules.tenancy.session_scope import tenant_session_factory


_PRECLAIM_RETRY_HEADER = "x-import-preclaim-retries"
_LEASE_RECOVERY_RETRY_HEADER = "x-import-lease-recovery-retries"
_PRECLAIM_RETRY_LIMIT = 2
_LEASE_RECOVERY_RETRY_LIMIT = 3
_TASK_RETRY_LIMIT = _PRECLAIM_RETRY_LIMIT + _LEASE_RECOVERY_RETRY_LIMIT
_worker_container: AppContainer | None = None


def _utc_now() -> datetime:
    return datetime.now(UTC)


class _TaskSender(Protocol):
    def apply_async(self, *, args: tuple[str, ...], task_id: str) -> object: ...


@dataclass(frozen=True, slots=True)
class _ClaimedDispatch:
    dispatch_id: UUID
    organization_id: UUID
    import_job_id: UUID
    task_id: str
    claim_token: UUID
    attempt_count: int


def _retry_preclaim(task: Task, error: ImportPreclaimDatabaseUnavailable) -> None:
    headers = _retry_headers(task)
    count = _header_int(headers.get(_PRECLAIM_RETRY_HEADER))
    if count >= _PRECLAIM_RETRY_LIMIT:
        raise error
    headers[_PRECLAIM_RETRY_HEADER] = str(count + 1)
    raise task.retry(
        exc=error,
        countdown=5,
        max_retries=_TASK_RETRY_LIMIT,
        headers=headers,
    )


def _retry_lease_recovery(
    task: Task,
    error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
    *,
    organization_id: UUID,
    import_job_id: UUID,
    countdown: int,
) -> None:
    """Retry a claimed-job recovery under an independent, finite transport budget."""
    headers = _retry_headers(task)
    count = _header_int(headers.get(_LEASE_RECOVERY_RETRY_HEADER))
    if count >= _LEASE_RECOVERY_RETRY_LIMIT:
        _persist_exhausted_recovery(
            organization_id=organization_id,
            import_job_id=import_job_id,
            error=error,
        )
        raise ImportRecoveryExhausted("IMPORT_TASK_RECOVERY_RETRY_EXHAUSTED") from error
    headers[_LEASE_RECOVERY_RETRY_HEADER] = str(count + 1)
    raise task.retry(
        exc=error,
        countdown=countdown,
        max_retries=_TASK_RETRY_LIMIT,
        headers=headers,
    )


def _retry_headers(task: Task) -> dict[str, str]:
    raw_headers = getattr(task.request, "headers", None)
    if not isinstance(raw_headers, dict):
        return {}
    return {str(key): str(value) for key, value in raw_headers.items()}


def _header_int(value: str | None) -> int:
    try:
        return int(value) if value is not None else 0
    except ValueError:
        return 0


def _get_worker_container() -> AppContainer:
    global _worker_container
    if _worker_container is None:
        _worker_container = build_container(get_settings())
    return _worker_container


@worker_process_init.connect  # type: ignore[misc]
def _initialize_worker_process(**_kwargs: object) -> None:
    _get_worker_container()


@worker_process_shutdown.connect  # type: ignore[misc]
def _shutdown_worker_process(**_kwargs: object) -> None:
    global _worker_container
    if _worker_container is not None:
        container = _worker_container
        try:
            container.close()
        finally:
            _worker_container = None


def _build_import_service(
    organization_id: UUID = INTERNAL_ORGANIZATION_ID,
) -> ImportService:
    container = _get_worker_container()
    session_factory = tenant_session_factory(
        container.session_factory,
        organization_id,
    )
    session = session_factory()
    return ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
        session_factory=session_factory,
        catalog_service=CatalogSnapshotService(session_factory),
        processing_lease_seconds=container.settings.import_processing_lease_seconds,
    )


def _persist_exhausted_recovery(
    *,
    organization_id: UUID,
    import_job_id: UUID,
    error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
) -> None:
    """Create a durable business retry when it is safe, then always let the task fail."""
    service = _build_import_service(organization_id)
    try:
        service.persist_exhausted_recovery(
            job_id=import_job_id,
            now=datetime.now(UTC),
            error=error,
        )
    except Exception as error:
        raise ImportRecoveryExhausted("IMPORT_RECOVERY_PERSIST_UNAVAILABLE") from error
    finally:
        _close_service_session(service)


def _close_service_session(service: ImportService) -> None:
    session = getattr(service, "_session", None)
    if isinstance(session, Session):
        session.close()


def _dispatch_import_outbox(
    *,
    session_factory: sessionmaker[Session],
    sender: _TaskSender,
    settings: Settings,
    now: datetime,
    clock: Callable[[], datetime],
) -> None:
    claimed: list[_ClaimedDispatch] = []
    with session_factory.begin() as session:
        dispatches = ImportRepository(session).claim_due_dispatches(
            now=now,
            lease_duration=timedelta(seconds=settings.import_outbox_lease_seconds),
            limit=settings.import_outbox_batch_size,
        )
        for model in dispatches:
            claim_token = model.claim_token
            if claim_token is None:
                raise RuntimeError("claimed import dispatch is missing its fencing token")
            claimed.append(
                _ClaimedDispatch(
                    dispatch_id=model.id,
                    organization_id=model.organization_id,
                    import_job_id=model.import_job_id,
                    task_id=model.task_id,
                    claim_token=claim_token,
                    attempt_count=model.attempt_count,
                )
            )

    for claim in claimed:
        try:
            sender.apply_async(
                args=(str(claim.organization_id), str(claim.import_job_id)),
                task_id=claim.task_id,
            )
        except Exception:
            outcome_now = max(now, clock())
            with session_factory.begin() as session:
                ImportRepository(session).release_dispatch(
                    dispatch_id=claim.dispatch_id,
                    claim_token=claim.claim_token,
                    now=outcome_now,
                    error_code=ImportErrorCode.BROKER_TEMPORARILY_UNAVAILABLE,
                    next_attempt_at=outcome_now
                    + _broker_retry_delay(claim.attempt_count),
                )
            continue
        outcome_now = max(now, clock())
        with session_factory.begin() as session:
            ImportRepository(session).mark_dispatch_sent(
                dispatch_id=claim.dispatch_id,
                claim_token=claim.claim_token,
                now=outcome_now,
            )


def _broker_retry_delay(attempt_count: int) -> timedelta:
    exponent = min(max(attempt_count - 1, 0), 6)
    return timedelta(seconds=min(300, 5 * (2**exponent)))


@shared_task(name="imports.dispatch_outbox")  # type: ignore[misc]
def dispatch_import_outbox() -> None:
    settings = get_settings()
    engine = create_engine_from_settings(settings)
    try:
        _dispatch_import_outbox(
            session_factory=create_session_factory(engine),
            sender=run_import_job,
            settings=settings,
            now=datetime.now(UTC),
            clock=_utc_now,
        )
    finally:
        engine.dispose()


@shared_task(bind=True, name="imports.run_job", autoretry_for=())  # type: ignore[misc]
def run_import_job(
    task: Task,
    organization_id: str,
    import_job_id: str | None = None,
) -> None:
    """Run one job; only a total database outage uses bounded Celery transport retry."""
    if import_job_id is None:
        import_job_id = organization_id
        tenant_id = INTERNAL_ORGANIZATION_ID
    else:
        try:
            tenant_id = UUID(organization_id)
        except ValueError:
            return
    try:
        job_id = UUID(import_job_id)
    except ValueError:
        return
    try:
        service = _build_import_service(tenant_id)
        try:
            service.run_job(job_id=job_id, now=datetime.now(UTC))
        finally:
            _close_service_session(service)
    except ImportNotFound:
        return
    except ImportPreclaimDatabaseUnavailable as error:
        _retry_preclaim(task, error)
    except ImportLeaseHeld as error:
        delay = max(1, ceil((error.retry_at - datetime.now(UTC)).total_seconds()))
        _retry_lease_recovery(
            task,
            error,
            organization_id=tenant_id,
            import_job_id=job_id,
            countdown=delay,
        )
    except ImportLeaseLost as error:
        _retry_lease_recovery(
            task,
            error,
            organization_id=tenant_id,
            import_job_id=job_id,
            countdown=1,
        )
    except ImportPostclaimDatabaseUnavailable as error:
        _retry_lease_recovery(
            task,
            error,
            organization_id=tenant_id,
            import_job_id=job_id,
            countdown=1,
        )
