from __future__ import annotations

from datetime import UTC, datetime
from math import ceil
from uuid import UUID

from celery import Task, shared_task  # type: ignore[import-untyped]
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.container import build_container
from app.modules.audit.service import AuditService
from app.modules.catalog.service import CatalogSnapshotService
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


_PRECLAIM_RETRY_HEADER = "x-import-preclaim-retries"
_LEASE_RECOVERY_RETRY_HEADER = "x-import-lease-recovery-retries"
_PRECLAIM_RETRY_LIMIT = 2
_LEASE_RECOVERY_RETRY_LIMIT = 3
_TASK_RETRY_LIMIT = _PRECLAIM_RETRY_LIMIT + _LEASE_RECOVERY_RETRY_LIMIT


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
    import_job_id: UUID,
    countdown: int,
) -> None:
    """Retry a claimed-job recovery under an independent, finite transport budget."""
    headers = _retry_headers(task)
    count = _header_int(headers.get(_LEASE_RECOVERY_RETRY_HEADER))
    if count >= _LEASE_RECOVERY_RETRY_LIMIT:
        _persist_exhausted_recovery(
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


def _build_import_service() -> ImportService:
    container = build_container(get_settings())
    session_factory = container.session_factory
    session = session_factory()
    return ImportService(
        session=session,
        repository=ImportRepository(session),
        upload_batch_repository=UploadBatchRepository(session),
        audit_service=AuditService(),
        session_factory=session_factory,
        catalog_service=CatalogSnapshotService(session_factory),
    )


def _persist_exhausted_recovery(
    *,
    import_job_id: UUID,
    error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
) -> None:
    """Create a durable business retry when it is safe, then always let the task fail."""
    service = _build_import_service()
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


@shared_task(bind=True, name="imports.run_job", autoretry_for=())  # type: ignore[misc]
def run_import_job(task: Task, import_job_id: str) -> None:
    """Run one job; only a total database outage uses bounded Celery transport retry."""
    try:
        job_id = UUID(import_job_id)
    except ValueError:
        return
    try:
        service = _build_import_service()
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
        _retry_lease_recovery(task, error, import_job_id=job_id, countdown=delay)
    except ImportLeaseLost as error:
        _retry_lease_recovery(task, error, import_job_id=job_id, countdown=1)
    except ImportPostclaimDatabaseUnavailable as error:
        _retry_lease_recovery(task, error, import_job_id=job_id, countdown=1)
