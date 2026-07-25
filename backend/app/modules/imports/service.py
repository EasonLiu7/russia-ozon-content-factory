from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import SchemaVersionUnsupported, select_import_manifest_schema_version
from app.modules.audit.service import AuditEventDraft, AuditService, SENSITIVE_KEYS
from app.modules.catalog import CatalogManifestError, canonicalize_manifest
from app.modules.imports.enums import ImportJobStatus
from app.modules.imports.models import ImportJob, ImportJobTransition
from app.modules.imports.repository import ImportRepository
from app.modules.imports.schemas import ImportErrorResponse, ImportJobView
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
    if getattr(diagnostic, "constraint_name", None) == "uq_import_jobs_account_idempotency":
        return True
    return isinstance(error.orig, sqlite3.IntegrityError) and str(error.orig) == (
        "UNIQUE constraint failed: import_jobs.account_id, import_jobs.idempotency_key"
    )


class ImportService:
    def __init__(
        self,
        *,
        session: Session,
        repository: ImportRepository,
        upload_batch_repository: UploadBatchRepository,
        audit_service: AuditService,
    ) -> None:
        self._session = session
        self._repository = repository
        self._upload_batches = upload_batch_repository
        self._audit = audit_service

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
            return self._replay(existing, request_digest), False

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
            return self._replay(existing, request_digest), False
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

    def _replay(self, job: ImportJob, request_digest: str) -> ImportJobView:
        if job.request_digest != request_digest:
            raise IdempotencyKeyReused()
        return self._view(job)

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
