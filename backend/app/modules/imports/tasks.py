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
    ImportService,
)
from app.modules.storage.repository import UploadBatchRepository


@shared_task(bind=True, name="imports.run_job", autoretry_for=(), max_retries=2)  # type: ignore[misc]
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
        if task.request.retries < 2:
            raise task.retry(exc=error, countdown=5, max_retries=2) from error
        raise
    except ImportLeaseHeld as error:
        delay = max(1, ceil((error.retry_at - datetime.now(UTC)).total_seconds()))
        raise task.retry(exc=error, countdown=delay) from error
    except ImportLeaseLost as error:
        raise task.retry(exc=error, countdown=1) from error
