from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError, TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import SchemaVersionUnsupported, select_import_manifest_schema_version
from app.core.pagination import (
    InvalidPageCursor,
    KeysetCursor,
    decode_keyset_cursor,
    encode_keyset_cursor,
)
from app.modules.audit.service import AuditEventDraft, AuditService, SENSITIVE_KEYS
from app.modules.catalog import CatalogManifestError, canonicalize_manifest
from app.modules.catalog.models import CaptureAttempt
from app.modules.catalog.service import (
    BeginCapture,
    CatalogServiceError,
    CatalogSnapshotService,
    SnapshotResult,
)
from app.modules.catalog.types import CaptureOutcome, CatalogErrorCode
from app.modules.imports.enums import ImportErrorCode, ImportJobStatus, OutboxStatus
from app.modules.imports.models import ImportDispatchOutbox, ImportJob, ImportJobTransition
from app.modules.imports.repository import ImportListRow, ImportRepository
from app.modules.imports.schemas import (
    ImportErrorResponse,
    ImportJobListItem,
    ImportJobListPage,
    ImportJobView,
)
from app.modules.imports.state_machine import classify_import_error, retry_delay
from app.modules.storage.models import UploadBatch, UploadBatchStatus
from app.modules.storage.repository import UploadBatchRepository


class ImportServiceError(RuntimeError):
    code = "IMPORT_CONTRACT_INVALID"


class ImportNotFound(ImportServiceError):
    code = "IMPORT_NOT_FOUND"


class IdempotencyKeyReused(ImportServiceError):
    code = "IDEMPOTENCY_KEY_REUSED"


class ImportContractInvalid(ImportServiceError):
    code = "IMPORT_CONTRACT_INVALID"


class ImportSecretFieldDetected(ImportServiceError):
    code = "IMPORT_SECRET_FIELD_DETECTED"


class ImportAccountScopeMismatch(ImportServiceError):
    code = "IMPORT_ACCOUNT_SCOPE_MISMATCH"


class ImportAssetMismatch(ImportServiceError):
    code = "IMPORT_ASSET_MISMATCH"


class ImportNotConfirmable(ImportServiceError):
    code = "IMPORT_NOT_CONFIRMABLE"


class UploadBatchIncomplete(ImportServiceError):
    code = "UPLOAD_BATCH_INCOMPLETE"


class ImportPreclaimDatabaseUnavailable(RuntimeError):
    """Only transaction-A connection failures may use Celery transport retry."""


class ImportPostclaimDatabaseUnavailable(RuntimeError):
    """A claimed job needs lease-based recovery, never preclaim transport retry."""

    def __init__(self, *, expected_fence: int, observed_lease_until: datetime | None) -> None:
        self.expected_fence = expected_fence
        self.observed_lease_until = observed_lease_until
        super().__init__("IMPORT_POSTCLAIM_DATABASE_UNAVAILABLE")


class ImportRecoveryExhausted(RuntimeError):
    """Finite task-level recovery ended without an acknowledgement-safe terminal result."""


class ImportLeaseHeld(RuntimeError):
    def __init__(self, *, expected_fence: int, observed_lease_until: datetime) -> None:
        self.expected_fence = expected_fence
        self.observed_lease_until = observed_lease_until
        self.retry_at = observed_lease_until
        super().__init__("IMPORT_LEASE_HELD")


class ImportLeaseLost(RuntimeError):
    """A stale worker lost its durable row-version fence and must not write."""

    def __init__(self, *, expected_fence: int, observed_lease_until: datetime | None) -> None:
        self.expected_fence = expected_fence
        self.observed_lease_until = observed_lease_until
        super().__init__("IMPORT_LEASE_LOST")


@dataclass(slots=True)
class _WorkerJob:
    account_id: UUID
    job_id: UUID
    upload_batch_id: UUID
    manifest_json: dict[str, object]
    manifest_semantic_digest: str
    fence: int
    last_heartbeat_at: datetime
    lease_until: datetime


def _request_digest(
    *, account_id: UUID, upload_batch_id: UUID, schema_version: str, semantic_digest: str
) -> str:
    encoded = json.dumps(
        {
            "account_id": str(account_id),
            "manifest_schema_version": schema_version,
            "manifest_semantic_digest": semantic_digest,
            "upload_batch_id": str(upload_batch_id),
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _reject_sensitive_fields(value: object) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ImportContractInvalid()
            normalized = re.sub(r"[-_\s]", "", key).casefold()
            if any(marker in normalized for marker in SENSITIVE_KEYS):
                raise ImportSecretFieldDetected()
            _reject_sensitive_fields(item)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for item in value:
            _reject_sensitive_fields(item)


def _is_idempotency_constraint_violation(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    if (
        getattr(diagnostic, "constraint_name", None)
        == "uq_import_jobs_org_account_idempotency"
    ):
        return True
    return isinstance(error.orig, sqlite3.IntegrityError) and str(error.orig) == (
        "UNIQUE constraint failed: import_jobs.organization_id, "
        "import_jobs.account_id, import_jobs.idempotency_key"
    )


class ImportService:
    def __init__(
        self,
        *,
        session: Session,
        repository: ImportRepository,
        upload_batch_repository: UploadBatchRepository,
        audit_service: AuditService,
        session_factory: sessionmaker[Session] | None = None,
        catalog_service: CatalogSnapshotService | None = None,
        clock: Callable[[], datetime] | None = None,
        processing_lease_seconds: int = 360,
    ) -> None:
        if processing_lease_seconds < 1:
            raise ValueError("processing lease seconds must be positive")
        self._session = session
        self._repository = repository
        self._upload_batches = upload_batch_repository
        self._audit = audit_service
        self._session_factory = session_factory or sessionmaker(
            bind=session.get_bind(), autoflush=False, expire_on_commit=False
        )
        self.catalog_service = catalog_service or CatalogSnapshotService(self._session_factory)
        self._clock = clock or (lambda: datetime.now(UTC))
        self._processing_lease_duration = timedelta(seconds=processing_lease_seconds)

    def create(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        idempotency_key: str,
        request_id: str,
        upload_batch_id: UUID,
        manifest: Mapping[str, object],
    ) -> tuple[ImportJobView, bool]:
        schema_version = self._schema_version(manifest)
        _reject_sensitive_fields(manifest)
        try:
            canonical = canonicalize_manifest(manifest)
        except CatalogManifestError as error:
            raise ImportContractInvalid() from error
        request_digest = _request_digest(
            account_id=account_id,
            upload_batch_id=upload_batch_id,
            schema_version=schema_version,
            semantic_digest=canonical.semantic_digest,
        )

        existing = self._repository.job_by_idempotency_key(
            account_id=account_id,
            idempotency_key=idempotency_key,
            for_update=False,
        )
        if existing is not None:
            return self._replay(
                existing,
                account_id=account_id,
                upload_batch_id=upload_batch_id,
                schema_version=schema_version,
                semantic_digest=canonical.semantic_digest,
                request_digest=request_digest,
            ), False

        batch = self._upload_batches.by_id_for_account(
            batch_id=upload_batch_id,
            account_id=account_id,
            for_update=True,
        )
        if batch is None:
            raise ImportAccountScopeMismatch()
        if batch.status is not UploadBatchStatus.CONFIRMED:
            raise UploadBatchIncomplete()
        self._ensure_batch_matches_manifest(batch=batch, persisted_manifest=canonical.persisted)

        now = datetime.now(UTC)
        job = ImportJob(
            id=uuid4(),
            account_id=account_id,
            upload_batch_id=upload_batch_id,
            idempotency_key=idempotency_key,
            request_digest=request_digest,
            manifest_schema_version=schema_version,
            manifest_semantic_digest=canonical.semantic_digest,
            manifest_json=canonical.persisted,
            status=ImportJobStatus.READY_TO_CONFIRM,
            created_at=now,
            updated_at=now,
        )
        try:
            with self._session.begin_nested():
                self._session.add(job)
                self._session.flush()
        except IntegrityError as error:
            if not _is_idempotency_constraint_violation(error):
                raise
            existing = self._repository.job_by_idempotency_key(
                account_id=account_id,
                idempotency_key=idempotency_key,
                for_update=False,
            )
            if existing is None:
                raise
            return self._replay(
                existing,
                account_id=account_id,
                upload_batch_id=upload_batch_id,
                schema_version=schema_version,
                semantic_digest=canonical.semantic_digest,
                request_digest=request_digest,
            ), False
        self._session.add(
            ImportJobTransition(
                id=uuid4(),
                account_id=account_id,
                import_job_id=job.id,
                from_status=None,
                to_status=job.status,
                reason_code="IMPORT_CREATED",
                attempt_number=0,
                request_id=request_id,
                created_at=now,
            )
        )
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=actor_id,
                action="imports.job.created",
                entity_type="import_job",
                entity_id=str(job.id),
                request_id=request_id,
                before=None,
                after={"status": job.status.value},
                context={
                    "import_job_id": str(job.id),
                    "status": job.status.value,
                    "upload_batch_id": str(upload_batch_id),
                },
            ),
        )
        self._session.flush()
        return self._view(job), True

    def get(self, *, account_id: UUID, job_id: UUID) -> ImportJobView:
        job = self._repository.job_by_id(
            account_id=account_id,
            job_id=job_id,
            for_update=False,
        )
        if job is None:
            raise ImportNotFound()
        return self._view(job)

    def list_page(
        self,
        *,
        account_id: UUID,
        limit: int,
        cursor: str | None,
        status: ImportJobStatus | None,
    ) -> ImportJobListPage:
        if limit < 1 or limit > 100:
            raise InvalidPageCursor()
        scope_digest = self._list_scope_digest(account_id=account_id, status=status)
        decoded_cursor = decode_keyset_cursor(cursor) if cursor is not None else None
        if decoded_cursor is not None and not hmac.compare_digest(
            decoded_cursor.scope_digest, scope_digest
        ):
            raise InvalidPageCursor()

        rows = self._repository.list_jobs_page(
            account_id=account_id,
            limit=limit,
            cursor=decoded_cursor,
            status=status,
        )
        page_rows = rows[:limit]
        failure_request_ids = self._repository.latest_failure_request_ids(
            account_id=account_id,
            jobs=[(row.id, row.status) for row in page_rows],
        )
        items = [
            self._list_item(
                row,
                last_error_request_id=failure_request_ids.get(row.id),
            )
            for row in page_rows
        ]
        next_cursor = None
        if len(rows) > limit and page_rows:
            boundary = page_rows[-1]
            next_cursor = encode_keyset_cursor(
                KeysetCursor(
                    created_at=self._as_utc(boundary.created_at),
                    id=boundary.id,
                    scope_digest=scope_digest,
                )
            )
        return ImportJobListPage(items=items, next_cursor=next_cursor)

    def confirm(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        job_id: UUID,
        confirmation_key: str,
        request_id: str,
    ) -> ImportJobView:
        if not confirmation_key:
            raise ImportContractInvalid()

        job = self._repository.job_by_id(
            account_id=account_id,
            job_id=job_id,
            for_update=True,
        )
        if job is None:
            raise ImportNotFound()
        if job.status is ImportJobStatus.FAILED_BLOCKED:
            raise ImportNotConfirmable()
        if job.status not in (ImportJobStatus.UPLOADING, ImportJobStatus.READY_TO_CONFIRM):
            return self._view(job)

        batch = self._upload_batches.by_id_for_account(
            batch_id=job.upload_batch_id,
            account_id=account_id,
            for_update=True,
        )
        if batch is None:
            raise ImportAccountScopeMismatch()
        if batch.status is not UploadBatchStatus.CONFIRMED:
            raise UploadBatchIncomplete()
        self._ensure_batch_matches_manifest(batch=batch, persisted_manifest=job.manifest_json)

        now = datetime.now(UTC)
        if job.status is ImportJobStatus.UPLOADING:
            self._repository.append_transition(
                job=job,
                target=ImportJobStatus.READY_TO_CONFIRM,
                reason_code="UPLOAD_BATCH_CONFIRMED",
                request_id=request_id,
                now=now,
            )
        self._repository.append_transition(
            job=job,
            target=ImportJobStatus.QUEUED,
            reason_code="IMPORT_CONFIRMED",
            request_id=request_id,
            now=now,
        )
        self._repository.add_dispatch(
            job=job,
            generation=1,
            task_id=f"import:{job.id}:{job.manifest_semantic_digest}:1",
            now=now,
        )
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=actor_id,
                action="imports.job.confirmed",
                entity_type="import_job",
                entity_id=str(job.id),
                request_id=request_id,
                before={"status": ImportJobStatus.READY_TO_CONFIRM.value},
                after={"status": ImportJobStatus.QUEUED.value},
                context={
                    "import_job_id": str(job.id),
                    "status": ImportJobStatus.QUEUED.value,
                    "dispatch_generation": 1,
                },
            ),
        )
        self._session.flush()
        return self._view(job)

    def run_job(self, *, job_id: UUID, now: datetime) -> ImportJobView:
        """Run one import with a durable row-version fence around every mutation."""
        now = self._as_utc(now)
        try:
            worker_job, terminal_view = self._start_worker_job(job_id=job_id, now=now)
        except (OperationalError, SQLAlchemyTimeoutError) as error:
            if self._is_preclaim_connection_failure(error):
                raise ImportPreclaimDatabaseUnavailable() from error
            raise
        if terminal_view is not None:
            return terminal_view
        assert worker_job is not None
        try:
            manifest = self._validated_worker_manifest(worker_job)
            self._mark_splitting(worker_job=worker_job, now=now)
            result = self._run_catalog(worker_job=worker_job, manifest=manifest, now=now)
            self._renew_lease(worker_job=worker_job, now=now)
            return self._complete_worker_job(worker_job=worker_job, now=now, result=result)
        except (ImportLeaseHeld, ImportLeaseLost):
            raise
        except (OperationalError, SQLAlchemyTimeoutError) as error:
            if self._is_connection_failure(error):
                raise self._postclaim_database_unavailable(worker_job) from error
            try:
                return self._record_worker_failure(worker_job=worker_job, now=now, error=error)
            except (OperationalError, SQLAlchemyTimeoutError) as recovery_error:
                if self._is_connection_failure(recovery_error):
                    raise self._postclaim_database_unavailable(worker_job) from recovery_error
                raise
        except Exception as error:
            try:
                return self._record_worker_failure(worker_job=worker_job, now=now, error=error)
            except (OperationalError, SQLAlchemyTimeoutError) as recovery_error:
                if self._is_connection_failure(recovery_error):
                    raise self._postclaim_database_unavailable(worker_job) from recovery_error
                raise

    def persist_exhausted_recovery(
        self,
        *,
        job_id: UUID,
        now: datetime,
        error: ImportPostclaimDatabaseUnavailable | ImportLeaseHeld | ImportLeaseLost,
    ) -> ImportJobView:
        """Persist one safe recovery dispatch without allowing a stale task to steal a fence."""
        current = self._as_utc(now)
        with self._session_factory.begin() as session:
            job = session.scalar(select(ImportJob).where(ImportJob.id == job_id).with_for_update())
            if job is None:
                raise ImportNotFound()
            if job.status in (ImportJobStatus.SUCCEEDED, ImportJobStatus.FAILED_BLOCKED):
                return self._view(job)
            repository = ImportRepository(session)
            lease_matches = self._lease_matches(
                current=job.processing_lease_until,
                observed=error.observed_lease_until,
            )
            owns_current_fence = job.row_version == error.expected_fence and lease_matches
            if not (
                isinstance(error, ImportPostclaimDatabaseUnavailable)
                and owns_current_fence
                and job.status in (ImportJobStatus.VALIDATING, ImportJobStatus.SPLITTING_SKUS)
            ):
                due_at = self._recovery_dispatch_due_at(job=job, now=current)
                self._ensure_future_recovery_dispatch(
                    session=session,
                    repository=repository,
                    job=job,
                    due_at=due_at,
                    created_at=current,
                )
                return self._view(job)
            job.processing_lease_until = None
            job.heartbeat_at = None
            job.last_error_code = ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE.value
            job.next_retry_at = current + timedelta(seconds=5)
            repository.append_transition(
                job=job,
                target=ImportJobStatus.FAILED_RETRYABLE,
                reason_code="TASK_RECOVERY_EXHAUSTED",
                request_id=self._worker_request_id(job),
                now=current,
            )
            self._create_recovery_dispatch(
                session=session,
                repository=repository,
                job=job,
                due_at=job.next_retry_at,
                created_at=current,
            )
            return self._view(job)

    @staticmethod
    def _lease_matches(*, current: datetime | None, observed: datetime | None) -> bool:
        if current is None or observed is None:
            return current is observed
        return ImportService._as_utc(current) == ImportService._as_utc(observed)

    def _recovery_dispatch_due_at(self, *, job: ImportJob, now: datetime) -> datetime:
        if (
            job.processing_lease_until is not None
            and self._as_utc(job.processing_lease_until) > now
        ):
            return self._as_utc(job.processing_lease_until)
        return now

    @staticmethod
    def _ensure_future_recovery_dispatch(
        *,
        session: Session,
        repository: ImportRepository,
        job: ImportJob,
        due_at: datetime,
        created_at: datetime,
    ) -> ImportDispatchOutbox:
        existing = session.scalar(
            select(ImportDispatchOutbox)
            .where(
                ImportDispatchOutbox.import_job_id == job.id,
                ImportDispatchOutbox.status == OutboxStatus.PENDING,
                ImportDispatchOutbox.last_error_code
                == ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE.value,
            )
            .order_by(ImportDispatchOutbox.dispatch_generation)
            .limit(1)
        )
        if existing is not None:
            if (
                existing.next_attempt_at is None
                or ImportService._as_utc(existing.next_attempt_at) < ImportService._as_utc(due_at)
            ):
                existing.next_attempt_at = due_at
            return existing
        return ImportService._create_recovery_dispatch(
            session=session,
            repository=repository,
            job=job,
            due_at=due_at,
            created_at=created_at,
        )

    @staticmethod
    def _create_recovery_dispatch(
        *,
        session: Session,
        repository: ImportRepository,
        job: ImportJob,
        due_at: datetime,
        created_at: datetime,
    ) -> ImportDispatchOutbox:
        generation = int(
            session.scalar(
                select(func.max(ImportDispatchOutbox.dispatch_generation)).where(
                    ImportDispatchOutbox.import_job_id == job.id
                )
            )
            or 0
        ) + 1
        dispatch = repository.add_dispatch(
            job=job,
            generation=generation,
            task_id=f"import:{job.id}:{job.manifest_semantic_digest}:{generation}",
            now=created_at,
        )
        dispatch.next_attempt_at = due_at
        dispatch.last_error_code = ImportErrorCode.DATABASE_TEMPORARILY_UNAVAILABLE.value
        return dispatch

    @staticmethod
    def _postclaim_database_unavailable(worker_job: _WorkerJob) -> ImportPostclaimDatabaseUnavailable:
        return ImportPostclaimDatabaseUnavailable(
            expected_fence=worker_job.fence,
            observed_lease_until=worker_job.lease_until,
        )

    def _start_worker_job(
        self, *, job_id: UUID, now: datetime
    ) -> tuple[_WorkerJob | None, ImportJobView | None]:
        with self._session_factory.begin() as session:
            job = session.scalar(select(ImportJob).where(ImportJob.id == job_id).with_for_update())
            if job is None:
                raise ImportNotFound()
            if job.status in (ImportJobStatus.SUCCEEDED, ImportJobStatus.FAILED_BLOCKED):
                return None, self._view(job)
            if (
                job.processing_lease_until is not None
                and self._as_utc(job.processing_lease_until) > now
            ):
                raise ImportLeaseHeld(
                    expected_fence=job.row_version,
                    observed_lease_until=self._as_utc(job.processing_lease_until),
                )
            repository = ImportRepository(session)
            if job.status is ImportJobStatus.FAILED_RETRYABLE:
                if (
                    job.next_retry_at is not None
                    and self._as_utc(job.next_retry_at) > now
                ):
                    return None, self._view(job)
                repository.append_transition(
                    job=job,
                    target=ImportJobStatus.QUEUED,
                    reason_code="IMPORT_RETRY_DUE",
                    request_id=self._worker_request_id(job),
                    now=now,
                )
                job.next_retry_at = None
                job.last_error_code = None
            if job.status is ImportJobStatus.QUEUED and job.attempt_count >= 3:
                return None, self._block_exhausted(job=job, repository=repository, now=now)
            if job.status is ImportJobStatus.QUEUED:
                job.attempt_count += 1
            job.processing_lease_until = now + self._processing_lease_duration
            job.heartbeat_at = now
            if job.status is ImportJobStatus.QUEUED:
                repository.append_transition(
                    job=job,
                    target=ImportJobStatus.VALIDATING,
                    reason_code="WORKER_STARTED",
                    request_id=self._worker_request_id(job),
                    now=now,
                )
            job.row_version += 1
            return (
                _WorkerJob(
                    account_id=job.account_id,
                    job_id=job.id,
                    upload_batch_id=job.upload_batch_id,
                    manifest_json=dict(job.manifest_json),
                    manifest_semantic_digest=job.manifest_semantic_digest,
                    fence=job.row_version,
                    last_heartbeat_at=now,
                    lease_until=self._as_utc(job.processing_lease_until),
                ),
                None,
            )

    def _validated_worker_manifest(self, worker_job: _WorkerJob) -> dict[str, object]:
        self._schema_version(worker_job.manifest_json)
        _reject_sensitive_fields(worker_job.manifest_json)
        try:
            canonical = canonicalize_manifest(worker_job.manifest_json)
        except CatalogManifestError as error:
            raise ImportContractInvalid() from error
        if canonical.semantic_digest != worker_job.manifest_semantic_digest:
            if (
                not canonical.has_ambiguous_asset_content_identity
                or canonical.legacy_semantic_digest != worker_job.manifest_semantic_digest
            ):
                raise ImportContractInvalid()
            worker_job.manifest_semantic_digest = canonical.semantic_digest
        with self._session_factory() as session:
            batch = UploadBatchRepository(session).by_id_for_account(
                batch_id=worker_job.upload_batch_id,
                account_id=worker_job.account_id,
                for_update=False,
            )
            if batch is None:
                raise ImportAccountScopeMismatch()
            if batch.status is not UploadBatchStatus.CONFIRMED:
                raise UploadBatchIncomplete()
            self._ensure_batch_matches_manifest(batch=batch, persisted_manifest=canonical.persisted)
        return canonical.persisted

    def _mark_splitting(self, *, worker_job: _WorkerJob, now: datetime) -> None:
        current = self._fresh_now(floor=worker_job.last_heartbeat_at, fallback=now)
        with self._session_factory.begin() as session:
            job = session.scalar(
                select(ImportJob).where(ImportJob.id == worker_job.job_id).with_for_update()
            )
            if job is None:
                raise ImportNotFound()
            if job.status in (ImportJobStatus.SUCCEEDED, ImportJobStatus.FAILED_BLOCKED):
                raise ImportLeaseLost(
                    expected_fence=worker_job.fence,
                    observed_lease_until=None,
                )
            self._require_fence(job=job, worker_job=worker_job, now=current)
            if job.status is ImportJobStatus.VALIDATING:
                ImportRepository(session).append_transition(
                    job=job,
                    target=ImportJobStatus.SPLITTING_SKUS,
                    reason_code="WORKER_VALIDATED",
                    request_id=self._worker_request_id(job),
                    now=current,
                )
            job.heartbeat_at = current
            job.processing_lease_until = current + self._processing_lease_duration
            job.row_version += 1
            worker_job.fence = job.row_version
            worker_job.last_heartbeat_at = current
            worker_job.lease_until = self._as_utc(job.processing_lease_until)

    def _renew_lease(self, *, worker_job: _WorkerJob, now: datetime) -> None:
        current = self._fresh_now(floor=worker_job.last_heartbeat_at, fallback=now)
        with self._session_factory.begin() as session:
            job = session.scalar(
                select(ImportJob).where(ImportJob.id == worker_job.job_id).with_for_update()
            )
            if job is None:
                raise ImportNotFound()
            self._require_fence(job=job, worker_job=worker_job, now=current)
            job.heartbeat_at = current
            job.processing_lease_until = current + self._processing_lease_duration
            job.row_version += 1
            worker_job.fence = job.row_version
            worker_job.last_heartbeat_at = current
            worker_job.lease_until = self._as_utc(job.processing_lease_until)

    def _run_catalog(
        self, *, worker_job: _WorkerJob, manifest: dict[str, object], now: datetime
    ) -> SnapshotResult:
        source = manifest.get("source")
        if not isinstance(source, Mapping):
            raise ImportContractInvalid()
        captured_at = source.get("captured_at")
        if not isinstance(captured_at, str):
            raise ImportContractInvalid()
        try:
            parsed_captured_at = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        except ValueError as error:
            raise ImportContractInvalid() from error
        if parsed_captured_at.tzinfo is None:
            raise ImportContractInvalid()
        platform = source.get("platform")
        supplier_product_id = source.get("supplier_product_id")
        product_url = source.get("product_url")
        collector_version = source.get("collector_version", "import-worker-v1")
        if (
            not isinstance(platform, str)
            or not isinstance(supplier_product_id, str)
            or not isinstance(product_url, str)
            or not isinstance(collector_version, str)
        ):
            raise ImportContractInvalid()
        command = BeginCapture(
            source_platform=platform,
            supplier_product_id=supplier_product_id,
            canonical_product_url=product_url,
            captured_at=parsed_captured_at,
            collector_version=collector_version,
            submitted_manifest_digest=worker_job.manifest_semantic_digest,
            upload_batch_id=worker_job.upload_batch_id,
        )
        self._renew_lease(worker_job=worker_job, now=now)
        attempt_id = self.catalog_service.get_or_begin_attempt(
            account_id=worker_job.account_id, command=command
        )
        self._renew_lease(worker_job=worker_job, now=now)
        try:
            self._renew_lease(worker_job=worker_job, now=now)
            result = self.catalog_service.persist_or_reuse_snapshot(
                account_id=worker_job.account_id,
                attempt_id=attempt_id,
                manifest=manifest,
            )
        except CatalogServiceError as error:
            if error.code is not CatalogErrorCode.VERSION_CONFLICT:
                raise
            result = self._completed_catalog_result(
                account_id=worker_job.account_id, attempt_id=attempt_id
            )
        self._renew_lease(worker_job=worker_job, now=now)
        outcome = (
            CaptureOutcome.REUSED_SNAPSHOT if result.reused else CaptureOutcome.CREATED_SNAPSHOT
        )
        self._renew_lease(worker_job=worker_job, now=now)
        self.catalog_service.finish_attempt_idempotently(
            account_id=worker_job.account_id,
            attempt_id=attempt_id,
            outcome=outcome,
            snapshot_id=result.snapshot_id,
            failure_code=None,
        )
        self._renew_lease(worker_job=worker_job, now=now)
        return result

    def _completed_catalog_result(self, *, account_id: UUID, attempt_id: UUID) -> SnapshotResult:
        with self._session_factory() as session:
            attempt = session.scalar(
                select(CaptureAttempt).where(
                    CaptureAttempt.id == attempt_id,
                    CaptureAttempt.account_id == account_id,
                )
            )
            if (
                attempt is None
                or attempt.snapshot_id is None
                or attempt.outcome
                not in (CaptureOutcome.CREATED_SNAPSHOT, CaptureOutcome.REUSED_SNAPSHOT)
            ):
                raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)
            return SnapshotResult(
                attempt_id=attempt.id,
                snapshot_id=attempt.snapshot_id,
                reused=attempt.outcome is CaptureOutcome.REUSED_SNAPSHOT,
            )

    def _complete_worker_job(
        self, *, worker_job: _WorkerJob, now: datetime, result: SnapshotResult
    ) -> ImportJobView:
        current = self._fresh_now(floor=worker_job.last_heartbeat_at, fallback=now)
        with self._session_factory.begin() as session:
            job = session.scalar(
                select(ImportJob).where(ImportJob.id == worker_job.job_id).with_for_update()
            )
            if job is None:
                raise ImportNotFound()
            if job.status in (ImportJobStatus.SUCCEEDED, ImportJobStatus.FAILED_BLOCKED):
                return self._view(job)
            self._require_fence(job=job, worker_job=worker_job, now=current)
            if job.status is not ImportJobStatus.SPLITTING_SKUS:
                raise ImportContractInvalid()
            repository = ImportRepository(session)
            job.snapshot_id = result.snapshot_id
            job.snapshot_reused = result.reused
            job.completed_at = current
            job.last_error_code = None
            job.next_retry_at = None
            job.processing_lease_until = None
            job.heartbeat_at = None
            repository.append_transition(
                job=job,
                target=ImportJobStatus.SUCCEEDED,
                reason_code="WORKER_SUCCEEDED",
                request_id=self._worker_request_id(job),
                now=current,
            )
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=None,
                    action="imports.job.succeeded",
                    entity_type="import_job",
                    entity_id=str(job.id),
                    request_id=self._worker_request_id(job),
                    before={"status": ImportJobStatus.SPLITTING_SKUS.value},
                    after={"status": ImportJobStatus.SUCCEEDED.value},
                    context={"import_job_id": str(job.id), "snapshot_reused": result.reused},
                ),
            )
            return self._view(job)

    def _record_worker_failure(
        self, *, worker_job: _WorkerJob, now: datetime, error: Exception
    ) -> ImportJobView:
        failure = classify_import_error(error)
        current = self._fresh_now(floor=worker_job.last_heartbeat_at, fallback=now)
        with self._session_factory.begin() as session:
            job = session.scalar(
                select(ImportJob).where(ImportJob.id == worker_job.job_id).with_for_update()
            )
            if job is None:
                raise ImportNotFound()
            if job.status in (ImportJobStatus.SUCCEEDED, ImportJobStatus.FAILED_BLOCKED):
                return self._view(job)
            self._require_fence(job=job, worker_job=worker_job, now=current)
            repository = ImportRepository(session)
            job.processing_lease_until = None
            job.heartbeat_at = None
            if failure.retryable and job.attempt_count < 3:
                delay = retry_delay(job.attempt_count)
                assert delay is not None
                job.last_error_code = failure.code.value
                job.next_retry_at = current + delay
                repository.append_transition(
                    job=job,
                    target=ImportJobStatus.FAILED_RETRYABLE,
                    reason_code="WORKER_RETRY_SCHEDULED",
                    request_id=self._worker_request_id(job),
                    now=current,
                )
                dispatch_generation = int(
                    session.scalar(
                        select(func.max(ImportDispatchOutbox.dispatch_generation)).where(
                            ImportDispatchOutbox.import_job_id == job.id
                        )
                    )
                    or 0
                ) + 1
                dispatch = repository.add_dispatch(
                    job=job,
                    generation=dispatch_generation,
                    task_id=(
                        f"import:{job.id}:{job.manifest_semantic_digest}:{dispatch_generation}"
                    ),
                    now=current,
                )
                dispatch.next_attempt_at = job.next_retry_at
                return self._view(job)
            return self._block_job(
                job=job,
                repository=repository,
                now=current,
                error_code=(
                    ImportErrorCode.IMPORT_RETRY_EXHAUSTED
                    if failure.retryable
                    else failure.code
                ),
            )

    def _block_exhausted(
        self, *, job: ImportJob, repository: ImportRepository, now: datetime
    ) -> ImportJobView:
        return self._block_job(
            job=job,
            repository=repository,
            now=now,
            error_code=ImportErrorCode.IMPORT_RETRY_EXHAUSTED,
        )

    def _block_job(
        self,
        *,
        job: ImportJob,
        repository: ImportRepository,
        now: datetime,
        error_code: ImportErrorCode,
    ) -> ImportJobView:
        job.last_error_code = error_code.value
        job.next_retry_at = None
        job.completed_at = now
        job.processing_lease_until = None
        job.heartbeat_at = None
        repository.append_transition(
            job=job,
            target=ImportJobStatus.FAILED_BLOCKED,
            reason_code=(
                "IMPORT_RETRY_EXHAUSTED"
                if error_code is ImportErrorCode.IMPORT_RETRY_EXHAUSTED
                else "WORKER_BLOCKED"
            ),
            request_id=self._worker_request_id(job),
            now=now,
        )
        return self._view(job)

    def _require_fence(self, *, job: ImportJob, worker_job: _WorkerJob, now: datetime) -> None:
        if (
            job.row_version != worker_job.fence
            or job.processing_lease_until is None
            or self._as_utc(job.processing_lease_until) < now
        ):
            raise ImportLeaseLost(
                expected_fence=worker_job.fence,
                observed_lease_until=(
                    self._as_utc(job.processing_lease_until)
                    if job.processing_lease_until is not None
                    else None
                ),
            )

    def _fresh_now(self, *, floor: datetime, fallback: datetime) -> datetime:
        current = self._as_utc(self._clock())
        return max(current, self._as_utc(floor), self._as_utc(fallback))

    @staticmethod
    def _is_preclaim_connection_failure(error: OperationalError | SQLAlchemyTimeoutError) -> bool:
        return ImportService._is_connection_failure(error)

    @staticmethod
    def _is_connection_failure(error: OperationalError | SQLAlchemyTimeoutError) -> bool:
        if not isinstance(error, OperationalError):
            return False
        if error.connection_invalidated:
            return True
        sqlstate = getattr(error.orig, "sqlstate", None)
        if not isinstance(sqlstate, str):
            sqlstate = getattr(error.orig, "pgcode", None)
        return isinstance(sqlstate, str) and sqlstate.startswith("08")

    @staticmethod
    def _worker_request_id(job: ImportJob) -> str:
        return f"worker:{job.id}:{job.attempt_count}"

    def _schema_version(self, manifest: Mapping[str, object]) -> str:
        value = manifest.get("schema_version")
        if not isinstance(value, str):
            raise ImportContractInvalid()
        try:
            return select_import_manifest_schema_version(value)
        except SchemaVersionUnsupported as error:
            raise ImportContractInvalid() from error

    def _ensure_batch_matches_manifest(
        self, *, batch: UploadBatch, persisted_manifest: Mapping[str, object]
    ) -> None:
        source = persisted_manifest.get("source")
        assets = persisted_manifest.get("assets")
        if not isinstance(source, Mapping) or not isinstance(assets, list):
            raise ImportContractInvalid()
        if source.get("platform") != batch.source_platform:
            raise ImportAccountScopeMismatch()
        if source.get("supplier_product_id") != batch.supplier_product_id:
            raise ImportAccountScopeMismatch()

        manifest_assets: dict[str, tuple[str, str, int]] = {}
        for item in assets:
            if not isinstance(item, Mapping):
                raise ImportContractInvalid()
            client_id = item.get("client_id")
            sha256 = item.get("sha256")
            content_type = item.get("content_type")
            byte_size = item.get("byte_size")
            if (
                not isinstance(client_id, str)
                or not isinstance(sha256, str)
                or not isinstance(content_type, str)
                or not isinstance(byte_size, int)
            ):
                raise ImportContractInvalid()
            manifest_assets[client_id] = (sha256, content_type, byte_size)
        batch_assets = {
            item.client_id: (item.sha256_hex, item.content_type, item.byte_size)
            for item in batch.items
        }
        if manifest_assets != batch_assets:
            raise ImportAssetMismatch()

    def _replay(
        self,
        job: ImportJob,
        *,
        account_id: UUID,
        upload_batch_id: UUID,
        schema_version: str,
        semantic_digest: str,
        request_digest: str,
    ) -> ImportJobView:
        if job.request_digest == request_digest:
            return self._view(job)
        if not self._matches_legacy_ambiguous_replay(
            job,
            account_id=account_id,
            upload_batch_id=upload_batch_id,
            schema_version=schema_version,
            semantic_digest=semantic_digest,
            request_digest=request_digest,
        ):
            raise IdempotencyKeyReused()
        return self._view(job)

    @staticmethod
    def _matches_legacy_ambiguous_replay(
        job: ImportJob,
        *,
        account_id: UUID,
        upload_batch_id: UUID,
        schema_version: str,
        semantic_digest: str,
        request_digest: str,
    ) -> bool:
        if (
            job.account_id != account_id
            or job.upload_batch_id != upload_batch_id
            or job.manifest_schema_version != schema_version
        ):
            return False
        if not isinstance(job.manifest_json, Mapping):
            return False
        try:
            canonical = canonicalize_manifest(job.manifest_json)
        except CatalogManifestError:
            return False
        if not canonical.has_ambiguous_asset_content_identity:
            return False
        if job.manifest_semantic_digest != canonical.legacy_semantic_digest:
            return False
        legacy_request_digest = _request_digest(
            account_id=job.account_id,
            upload_batch_id=job.upload_batch_id,
            schema_version=job.manifest_schema_version,
            semantic_digest=canonical.legacy_semantic_digest,
        )
        current_request_digest = _request_digest(
            account_id=account_id,
            upload_batch_id=upload_batch_id,
            schema_version=schema_version,
            semantic_digest=semantic_digest,
        )
        return (
            job.request_digest == legacy_request_digest
            and canonical.semantic_digest == semantic_digest
            and request_digest == current_request_digest
        )

    @staticmethod
    def _list_scope_digest(
        *, account_id: UUID, status: ImportJobStatus | None
    ) -> str:
        encoded = json.dumps(
            {
                "account_id": str(account_id),
                "resource": "imports",
                "status": status.value if status is not None else None,
                "version": 1,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _list_item(
        row: ImportListRow,
        *,
        last_error_request_id: str | None,
    ) -> ImportJobListItem:
        supplier_product_id, title_zh, asset_count, sku_count = (
            ImportService._manifest_list_projection(row.manifest_json)
        )
        is_failed = row.status in (
            ImportJobStatus.FAILED_RETRYABLE,
            ImportJobStatus.FAILED_BLOCKED,
        )
        return ImportJobListItem(
            id=row.id,
            status=row.status,
            supplier_product_id=supplier_product_id,
            title_zh=title_zh,
            declared_asset_count=asset_count,
            declared_sku_count=sku_count,
            snapshot_id=row.snapshot_id,
            source_product_id=row.source_product_id,
            retry_count=max(row.retry_count - 1, 0),
            next_retry_at=(
                ImportService._as_utc(row.next_retry_at)
                if row.next_retry_at is not None
                else None
            ),
            error_code=row.error_code,
            last_error_request_id=last_error_request_id if is_failed else None,
            created_at=ImportService._as_utc(row.created_at),
            updated_at=ImportService._as_utc(row.updated_at),
        )

    @staticmethod
    def _manifest_list_projection(
        manifest: object,
    ) -> tuple[str, str, int, int]:
        if not isinstance(manifest, Mapping):
            raise ImportContractInvalid()
        source = manifest.get("source")
        product = manifest.get("product")
        assets = manifest.get("assets")
        skus = manifest.get("skus")
        if (
            not isinstance(source, Mapping)
            or not isinstance(product, Mapping)
            or not isinstance(assets, list)
            or not isinstance(skus, list)
        ):
            raise ImportContractInvalid()
        supplier_product_id = source.get("supplier_product_id")
        title_zh = product.get("title_zh")
        if not isinstance(supplier_product_id, str) or not isinstance(title_zh, str):
            raise ImportContractInvalid()
        return supplier_product_id, title_zh, len(assets), len(skus)

    @staticmethod
    def _view(job: ImportJob) -> ImportJobView:
        return ImportJobView(
            id=job.id,
            status=job.status,
            status_url=f"/api/v1/imports/{job.id}",
            retry_count=max(job.attempt_count - 1, 0),
            next_retry_at=(
                ImportService._as_utc(job.next_retry_at)
                if job.next_retry_at is not None
                else None
            ),
            snapshot_id=job.snapshot_id,
            snapshot_reused=job.snapshot_reused,
            error=(
                ImportErrorResponse(code=job.last_error_code)
                if job.last_error_code is not None
                else None
            ),
            created_at=ImportService._as_utc(job.created_at),
            updated_at=ImportService._as_utc(job.updated_at),
        )

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
