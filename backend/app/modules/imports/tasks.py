from __future__ import annotations

from datetime import UTC, datetime
from math import ceil
from uuid import UUID

from celery import Task, shared_task  # type: ignore[import-untyped]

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
    ImportService,
)
from app.modules.storage.repository import UploadBatchRepository


_PRECLAIM_RETRY_HEADER = "x-import-preclaim-retries"


def _retry_preclaim(task: Task, error: ImportPreclaimDatabaseUnavailable) -> None:
    headers = _retry_headers(task)
    count = _header_int(headers.get(_PRECLAIM_RETRY_HEADER))
    if count >= 2:
        raise error
    headers[_PRECLAIM_RETRY_HEADER] = str(count + 1)
    raise task.retry(
        exc=error,
        countdown=5,
        max_retries=task.request.retries + 1,
        headers=headers,
    )


def _retry_lease_recovery(task: Task, error: Exception, *, countdown: int) -> None:
    """Lease recovery is durable and must not share the bounded preclaim budget."""
    raise task.retry(
        exc=error,
        countdown=countdown,
        max_retries=task.request.retries + 1,
        headers=_retry_headers(task),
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


@shared_task(bind=True, name="imports.run_job", autoretry_for=())  # type: ignore[misc]
def run_import_job(task: Task, import_job_id: str) -> None:
    """Run one job; only a total database outage uses bounded Celery transport retry."""
    try:
        job_id = UUID(import_job_id)
    except ValueError:
        return
    try:
        container = build_container(get_settings())
        session_factory = container.session_factory
        with session_factory() as session:
            service = ImportService(
                session=session,
                repository=ImportRepository(session),
                upload_batch_repository=UploadBatchRepository(session),
                audit_service=AuditService(),
                session_factory=session_factory,
                catalog_service=CatalogSnapshotService(session_factory),
            )
            service.run_job(job_id=job_id, now=datetime.now(UTC))
    except ImportNotFound:
        return
    except ImportPreclaimDatabaseUnavailable as error:
        _retry_preclaim(task, error)
    except ImportLeaseHeld as error:
        delay = max(1, ceil((error.retry_at - datetime.now(UTC)).total_seconds()))
        _retry_lease_recovery(task, error, countdown=delay)
    except ImportLeaseLost as error:
        _retry_lease_recovery(task, error, countdown=1)
    except ImportPostclaimDatabaseUnavailable as error:
        _retry_lease_recovery(task, error, countdown=1)
