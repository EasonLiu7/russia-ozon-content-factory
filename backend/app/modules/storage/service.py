from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account
from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.storage.repository import UploadBatchRepository
from app.modules.storage.schemas import (
    CreateUploadBatchRequest,
    CreateUploadBatchResponse,
    UploadItemPresignResponse,
)
from app.modules.storage.types import (
    MAX_PENDING_ACCOUNT_BYTES,
    MAX_PRESIGN_SECONDS,
    UNCONFIRMED_RETENTION_DAYS,
    ObjectStorage,
    original_object_key,
)


class IdempotencyKeyReused(RuntimeError):
    def __init__(self) -> None:
        super().__init__("idempotency key was used with a different request")
        self.code = "IDEMPOTENCY_KEY_REUSED"


class UploadPendingQuotaExceeded(RuntimeError):
    def __init__(self) -> None:
        super().__init__("account pending upload quota exceeded")
        self.code = "UPLOAD_PENDING_QUOTA_EXCEEDED"


def canonical_request_digest(request: CreateUploadBatchRequest) -> str:
    canonical_items = sorted(
        (item.model_dump(mode="json") for item in request.items),
        key=lambda item: str(item["client_id"]),
    )
    encoded = json.dumps(
        {
            "supplier_product_id": request.supplier_product_id,
            "items": canonical_items,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class UploadBatchService:
    """Creates upload batches inside a transaction owned by the caller."""

    def __init__(
        self,
        *,
        session: Session,
        repository: UploadBatchRepository,
        storage: ObjectStorage,
        audit_service: AuditService,
    ) -> None:
        self._session = session
        self._repository = repository
        self._storage = storage
        self._audit = audit_service

    def create(
        self,
        *,
        account_id: UUID,
        idempotency_key: str,
        request_id: str,
        request: CreateUploadBatchRequest,
    ) -> CreateUploadBatchResponse:
        request_digest = canonical_request_digest(request)
        existing = self._repository.by_account_and_idempotency_key(
            account_id=account_id, idempotency_key=idempotency_key
        )
        if existing is not None:
            return self._replay(existing=existing, request_digest=request_digest)

        self._lock_account(account_id)
        existing = self._repository.by_account_and_idempotency_key(
            account_id=account_id, idempotency_key=idempotency_key
        )
        if existing is not None:
            return self._replay(existing=existing, request_digest=request_digest)

        total_byte_size = sum(item.byte_size for item in request.items)
        pending_bytes = self._repository.pending_bytes_for_account(account_id=account_id)
        if pending_bytes + total_byte_size > MAX_PENDING_ACCOUNT_BYTES:
            raise UploadPendingQuotaExceeded()

        created_at = datetime.now(UTC)
        cleanup_after = created_at + timedelta(days=UNCONFIRMED_RETENTION_DAYS)
        snapshot_id = uuid4()
        batch = UploadBatch(
            id=uuid4(),
            snapshot_id=snapshot_id,
            account_id=account_id,
            source_platform="1688",
            supplier_product_id=request.supplier_product_id,
            idempotency_key=idempotency_key,
            request_digest=request_digest,
            status=UploadBatchStatus.OPEN,
            item_count=len(request.items),
            total_byte_size=total_byte_size,
            cleanup_after=cleanup_after,
        )
        upload_items: list[UploadItem] = []
        declarations = sorted(request.items, key=lambda declaration: declaration.client_id)
        for declaration in declarations:
            checksum_base64 = base64.b64encode(bytes.fromhex(declaration.sha256)).decode("ascii")
            item = UploadItem(
                id=uuid4(),
                batch_id=batch.id,
                client_id=declaration.client_id,
                object_key=original_object_key(
                    supplier_product_id=request.supplier_product_id,
                    snapshot_id=snapshot_id,
                    sha256=declaration.sha256,
                    content_type=declaration.content_type,
                ),
                original_filename=declaration.filename,
                content_type=declaration.content_type,
                byte_size=declaration.byte_size,
                sha256_hex=declaration.sha256,
                checksum_sha256_base64=checksum_base64,
            )
            upload_items.append(item)
        if not self._claim_batch(batch):
            existing = self._repository.by_account_and_idempotency_key(
                account_id=account_id, idempotency_key=idempotency_key
            )
            if existing is None:
                raise RuntimeError("idempotency conflict winner could not be loaded")
            return self._replay(existing=existing, request_digest=request_digest)
        self._session.add_all(upload_items)
        self._session.flush()

        responses = self._presign(upload_items)
        metadata: dict[str, object] = {
            "item_count": batch.item_count,
            "total_byte_size": batch.total_byte_size,
            "supplier_product_id": batch.supplier_product_id,
            "status": batch.status.value,
        }
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account_id,
                action="storage.upload_batch.created",
                entity_type="upload_batch",
                entity_id=str(batch.id),
                request_id=request_id,
                before=None,
                after=metadata,
                context=metadata,
            ),
        )
        self._session.flush()
        return CreateUploadBatchResponse(
            batch_id=batch.id,
            snapshot_id=batch.snapshot_id,
            status=batch.status,
            cleanup_after=cleanup_after,
            items=responses,
        )

    def _replay(
        self, *, existing: UploadBatch, request_digest: str
    ) -> CreateUploadBatchResponse:
        if existing.request_digest != request_digest:
            raise IdempotencyKeyReused()
        responses: list[UploadItemPresignResponse] = []
        for item in sorted(existing.items, key=lambda candidate: candidate.client_id):
            if (
                existing.status is UploadBatchStatus.OPEN
                and item.status is UploadItemStatus.PENDING
            ):
                responses.extend(self._presign([item]))
            else:
                responses.append(self._without_upload(item))
        self._session.flush()
        return CreateUploadBatchResponse(
            batch_id=existing.id,
            snapshot_id=existing.snapshot_id,
            status=existing.status,
            cleanup_after=existing.cleanup_after,
            items=responses,
        )

    def _lock_account(self, account_id: UUID) -> None:
        self._session.execute(
            select(Account.id).where(Account.id == account_id).with_for_update()
        )

    def _claim_batch(self, batch: UploadBatch) -> bool:
        values: dict[str, object] = {
            "id": batch.id,
            "snapshot_id": batch.snapshot_id,
            "account_id": batch.account_id,
            "source_platform": batch.source_platform,
            "supplier_product_id": batch.supplier_product_id,
            "idempotency_key": batch.idempotency_key,
            "request_digest": batch.request_digest,
            "status": batch.status.value,
            "item_count": batch.item_count,
            "total_byte_size": batch.total_byte_size,
            "cleanup_after": batch.cleanup_after,
        }
        dialect_name = self._session.get_bind().dialect.name
        if dialect_name == "postgresql":
            statement = (
                postgresql_insert(UploadBatch)
                .values(values)
                .on_conflict_do_nothing(
                    index_elements=[UploadBatch.account_id, UploadBatch.idempotency_key]
                )
                .returning(UploadBatch.id)
            )
            return self._session.scalar(statement) is not None
        if dialect_name == "sqlite":
            statement = (
                sqlite_insert(UploadBatch)
                .values(values)
                .on_conflict_do_nothing(
                    index_elements=[UploadBatch.account_id, UploadBatch.idempotency_key]
                )
                .returning(UploadBatch.id)
            )
            return self._session.scalar(statement) is not None
        raise RuntimeError("upload batch creation requires PostgreSQL or SQLite")

    def _presign(self, items: list[UploadItem]) -> list[UploadItemPresignResponse]:
        responses: list[UploadItemPresignResponse] = []
        for item in items:
            presigned = self._storage.create_presigned_put(
                object_key=item.object_key,
                content_type=item.content_type,
                byte_size=item.byte_size,
                checksum_sha256_base64=item.checksum_sha256_base64,
                expires_seconds=MAX_PRESIGN_SECONDS,
                if_none_match="*",
            )
            item.presign_expires_at = presigned.expires_at
            responses.append(
                UploadItemPresignResponse(
                    client_id=item.client_id,
                    object_key=item.object_key,
                    checksum_sha256_base64=item.checksum_sha256_base64,
                    upload_url=presigned.url,
                    required_headers=dict(presigned.required_headers),
                    expires_at=presigned.expires_at,
                )
            )
        return responses

    @staticmethod
    def _without_upload(item: UploadItem) -> UploadItemPresignResponse:
        return UploadItemPresignResponse(
            client_id=item.client_id,
            object_key=item.object_key,
            checksum_sha256_base64=item.checksum_sha256_base64,
        )
