from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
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
from app.modules.storage.s3 import ObjectNotFound, StorageUnavailable
from app.modules.storage.schemas import (
    CreateUploadBatchRequest,
    CreateUploadBatchResponse,
    UploadItemPresignResponse,
    UploadItemResult,
)
from app.modules.storage.types import (
    MAX_PENDING_ACCOUNT_BYTES,
    MAX_PRESIGN_SECONDS,
    UNCONFIRMED_RETENTION_DAYS,
    ObjectStorage,
    PresignedUpload,
    StoredObjectMetadata,
    original_object_key,
)
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


ALLOWED_ITEM_TRANSITIONS = {
    UploadItemStatus.PENDING: {
        UploadItemStatus.UPLOADED,
        UploadItemStatus.EXPIRED,
        UploadItemStatus.CLEANUP_PENDING,
    },
    UploadItemStatus.UPLOADED: {
        UploadItemStatus.CONFIRMED,
        UploadItemStatus.FAILED_INTEGRITY,
        UploadItemStatus.CLEANUP_PENDING,
    },
    UploadItemStatus.EXPIRED: {
        UploadItemStatus.PENDING,
        UploadItemStatus.CLEANUP_PENDING,
    },
    UploadItemStatus.FAILED_INTEGRITY: {UploadItemStatus.CLEANUP_PENDING},
    UploadItemStatus.CLEANUP_PENDING: {UploadItemStatus.CLEANED},
    UploadItemStatus.CONFIRMED: set(),
    UploadItemStatus.CLEANED: set(),
}

_ALLOWED_BATCH_TRANSITIONS = {
    UploadBatchStatus.OPEN: {
        UploadBatchStatus.PARTIALLY_UPLOADED,
        UploadBatchStatus.BLOCKED,
        UploadBatchStatus.EXPIRED,
    },
    UploadBatchStatus.PARTIALLY_UPLOADED: {
        UploadBatchStatus.READY_TO_CONFIRM,
        UploadBatchStatus.BLOCKED,
        UploadBatchStatus.EXPIRED,
    },
    UploadBatchStatus.READY_TO_CONFIRM: {
        UploadBatchStatus.CONFIRMED,
        UploadBatchStatus.BLOCKED,
        UploadBatchStatus.EXPIRED,
    },
    UploadBatchStatus.EXPIRED: {UploadBatchStatus.OPEN},
    UploadBatchStatus.CONFIRMED: set(),
    UploadBatchStatus.BLOCKED: set(),
}

_NEXT_BATCH_PROGRESS_STATUS = {
    UploadBatchStatus.OPEN: UploadBatchStatus.PARTIALLY_UPLOADED,
    UploadBatchStatus.PARTIALLY_UPLOADED: UploadBatchStatus.READY_TO_CONFIRM,
    UploadBatchStatus.READY_TO_CONFIRM: UploadBatchStatus.CONFIRMED,
}
_TERMINAL_BATCH_STATUSES = {
    UploadBatchStatus.CONFIRMED,
    UploadBatchStatus.BLOCKED,
    UploadBatchStatus.EXPIRED,
}
_UNCHANGED = object()


class IdempotencyKeyReused(RuntimeError):
    def __init__(self) -> None:
        super().__init__("idempotency key was used with a different request")
        self.code = "IDEMPOTENCY_KEY_REUSED"


class UploadPendingQuotaExceeded(RuntimeError):
    def __init__(self) -> None:
        super().__init__("account pending upload quota exceeded")
        self.code = "UPLOAD_PENDING_QUOTA_EXCEEDED"


class UploadBatchNotFound(LookupError):
    def __init__(self) -> None:
        super().__init__("upload batch was not found")
        self.code = "UPLOAD_BATCH_NOT_FOUND"


class UploadItemNotFound(LookupError):
    def __init__(self) -> None:
        super().__init__("upload item was not found")
        self.code = "UPLOAD_ITEM_NOT_FOUND"


class UploadInvalidState(RuntimeError):
    def __init__(self) -> None:
        super().__init__("upload state transition is not permitted")
        self.code = "UPLOAD_INVALID_STATE"


class UploadLifecycleUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("upload lifecycle is temporarily unavailable")
        self.code = "STORAGE_TEMPORARILY_UNAVAILABLE"


def transition_item_status(item: UploadItem, target: UploadItemStatus) -> bool:
    previous = item.status
    if previous is target:
        return False
    if target not in ALLOWED_ITEM_TRANSITIONS[previous]:
        raise UploadInvalidState()
    item.status = target
    return True


def transition_batch_status(batch: UploadBatch, target: UploadBatchStatus) -> bool:
    previous = batch.status
    if previous is target:
        return False
    if target not in _ALLOWED_BATCH_TRANSITIONS[previous]:
        raise UploadInvalidState()
    batch.status = target
    return True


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
    """Manages upload batches inside a transaction owned by the caller."""

    def __init__(
        self,
        *,
        session: Session,
        repository: UploadBatchRepository,
        storage: ObjectStorage,
        audit_service: AuditService,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
        presign_seconds: int = MAX_PRESIGN_SECONDS,
    ) -> None:
        if not 1 <= presign_seconds <= MAX_PRESIGN_SECONDS:
            raise ValueError("presign seconds must be between 1 and 900")
        self._session = session
        self._repository = repository
        self._storage = storage
        self._audit = audit_service
        self._organization_id = organization_id
        self._presign_seconds = presign_seconds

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
            organization_id=self._organization_id,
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
                    organization_id=self._organization_id,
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

    def get_batch(
        self,
        *,
        account_id: UUID,
        batch_id: UUID,
    ) -> CreateUploadBatchResponse:
        batch = self._owned_batch(
            account_id=account_id,
            batch_id=batch_id,
            for_update=False,
        )
        return self._batch_response(
            batch,
            [self._without_upload(item) for item in self._sorted_items(batch)],
        )

    def refresh(
        self,
        *,
        account_id: UUID,
        batch_id: UUID,
        client_ids: list[str],
        request_id: str,
    ) -> CreateUploadBatchResponse:
        batch = self._owned_batch(
            account_id=account_id,
            batch_id=batch_id,
            for_update=True,
        )
        responses: list[UploadItemPresignResponse] = []
        refreshed_expired_item = False
        for item in self._selected_items(batch, client_ids):
            if item.status not in {UploadItemStatus.PENDING, UploadItemStatus.EXPIRED}:
                responses.append(self._without_upload(item))
                continue

            presigned = self._presign_one(item)
            if item.status is UploadItemStatus.EXPIRED:
                self._transition_item(
                    batch=batch,
                    item=item,
                    target=UploadItemStatus.PENDING,
                    account_id=account_id,
                    request_id=request_id,
                )
                self._derive_and_transition_batch(
                    batch=batch,
                    account_id=account_id,
                    request_id=request_id,
                )
                refreshed_expired_item = True
            responses.append(self._presigned_response(item, presigned))

        if refreshed_expired_item:
            self._recover_expired_batch_after_refresh(
                batch=batch,
                account_id=account_id,
                request_id=request_id,
            )
        self._session.flush()
        return self._batch_response(batch, responses)

    def confirm(
        self,
        *,
        account_id: UUID,
        batch_id: UUID,
        client_ids: list[str],
        request_id: str,
    ) -> CreateUploadBatchResponse:
        batch = self._owned_batch(
            account_id=account_id,
            batch_id=batch_id,
            for_update=True,
        )
        responses: list[UploadItemPresignResponse] = []
        for item in self._selected_items(batch, client_ids):
            stable_result = self._stable_result(item.status)
            if stable_result is not None:
                responses.append(self._without_upload(item, result=stable_result))
                continue
            if item.status not in {UploadItemStatus.PENDING, UploadItemStatus.UPLOADED}:
                responses.append(self._without_upload(item, result="invalid_state"))
                continue

            try:
                metadata = self._storage.head(object_key=item.object_key)
            except ObjectNotFound:
                responses.append(self._without_upload(item, result="object_not_found"))
                continue
            except StorageUnavailable:
                responses.append(self._without_upload(item, result="storage_unavailable"))
                continue

            if item.status is UploadItemStatus.PENDING:
                self._transition_item(
                    batch=batch,
                    item=item,
                    target=UploadItemStatus.UPLOADED,
                    account_id=account_id,
                    request_id=request_id,
                )
                self._derive_and_transition_batch(
                    batch=batch,
                    account_id=account_id,
                    request_id=request_id,
                )

            if not self._metadata_matches(item, metadata):
                self._transition_item(
                    batch=batch,
                    item=item,
                    target=UploadItemStatus.FAILED_INTEGRITY,
                    account_id=account_id,
                    request_id=request_id,
                    failure_code="UPLOAD_OBJECT_CONFLICT",
                )
                self._derive_and_transition_batch(
                    batch=batch,
                    account_id=account_id,
                    request_id=request_id,
                )
                responses.append(self._without_upload(item, result="failed_integrity"))
                continue

            confirmed_at = datetime.now(UTC)
            self._transition_item(
                batch=batch,
                item=item,
                target=UploadItemStatus.CONFIRMED,
                account_id=account_id,
                request_id=request_id,
                failure_code=None,
                confirmed_at=confirmed_at,
            )
            self._derive_and_transition_batch(
                batch=batch,
                account_id=account_id,
                request_id=request_id,
            )
            responses.append(self._without_upload(item, result="confirmed"))

        self._session.flush()
        return self._batch_response(batch, responses)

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
            "organization_id": batch.organization_id,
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
                    index_elements=[
                        UploadBatch.organization_id,
                        UploadBatch.account_id,
                        UploadBatch.idempotency_key,
                    ]
                )
                .returning(UploadBatch.id)
            )
            return self._session.scalar(statement) is not None
        if dialect_name == "sqlite":
            statement = (
                sqlite_insert(UploadBatch)
                .values(values)
                .on_conflict_do_nothing(
                    index_elements=[
                        UploadBatch.organization_id,
                        UploadBatch.account_id,
                        UploadBatch.idempotency_key,
                    ]
                )
                .returning(UploadBatch.id)
            )
            return self._session.scalar(statement) is not None
        raise RuntimeError("upload batch creation requires PostgreSQL or SQLite")

    def _presign(self, items: list[UploadItem]) -> list[UploadItemPresignResponse]:
        responses: list[UploadItemPresignResponse] = []
        for item in items:
            responses.append(self._presigned_response(item, self._presign_one(item)))
        return responses

    def _presign_one(self, item: UploadItem) -> PresignedUpload:
        presigned = self._storage.create_presigned_put(
            object_key=item.object_key,
            content_type=item.content_type,
            byte_size=item.byte_size,
            checksum_sha256_base64=item.checksum_sha256_base64,
            expires_seconds=self._presign_seconds,
            if_none_match="*",
        )
        item.presign_expires_at = presigned.expires_at
        return presigned

    @staticmethod
    def _presigned_response(
        item: UploadItem,
        presigned: PresignedUpload,
    ) -> UploadItemPresignResponse:
        return UploadItemPresignResponse(
            client_id=item.client_id,
            object_key=item.object_key,
            checksum_sha256_base64=item.checksum_sha256_base64,
            status=item.status,
            failure_code=item.failure_code,
            upload_url=presigned.url,
            required_headers=dict(presigned.required_headers),
            expires_at=presigned.expires_at,
        )

    @staticmethod
    def _without_upload(
        item: UploadItem,
        *,
        result: UploadItemResult | None = None,
    ) -> UploadItemPresignResponse:
        return UploadItemPresignResponse(
            client_id=item.client_id,
            object_key=item.object_key,
            checksum_sha256_base64=item.checksum_sha256_base64,
            status=item.status,
            failure_code=item.failure_code,
            result=result,
        )

    def _owned_batch(
        self,
        *,
        account_id: UUID,
        batch_id: UUID,
        for_update: bool,
    ) -> UploadBatch:
        try:
            batch = self._repository.by_id_for_account(
                account_id=account_id,
                batch_id=batch_id,
                for_update=for_update,
            )
        except SQLAlchemyError as error:
            raise UploadLifecycleUnavailable() from error
        if batch is None:
            raise UploadBatchNotFound()
        return batch

    @staticmethod
    def _sorted_items(batch: UploadBatch) -> list[UploadItem]:
        return sorted(batch.items, key=lambda item: item.client_id)

    def _selected_items(
        self,
        batch: UploadBatch,
        client_ids: list[str],
    ) -> list[UploadItem]:
        by_client_id = {item.client_id: item for item in batch.items}
        selected: list[UploadItem] = []
        for client_id in dict.fromkeys(client_ids):
            try:
                selected.append(by_client_id[client_id])
            except KeyError as error:
                raise UploadItemNotFound() from error
        return selected

    @staticmethod
    def _metadata_matches(item: UploadItem, metadata: StoredObjectMetadata) -> bool:
        return (
            item.byte_size == metadata.byte_size
            and item.content_type == metadata.content_type
            and hmac.compare_digest(
                item.checksum_sha256_base64,
                metadata.checksum_sha256_base64,
            )
        )

    def _transition_item(
        self,
        *,
        batch: UploadBatch,
        item: UploadItem,
        target: UploadItemStatus,
        account_id: UUID,
        request_id: str,
        failure_code: str | None | object = _UNCHANGED,
        confirmed_at: datetime | None | object = _UNCHANGED,
    ) -> bool:
        previous = item.status
        before = self._item_audit_state(item)
        if not transition_item_status(item, target):
            return False
        if failure_code is not _UNCHANGED:
            item.failure_code = cast(str | None, failure_code)
        if confirmed_at is not _UNCHANGED:
            item.confirmed_at = cast(datetime | None, confirmed_at)
        after = self._item_audit_state(item)
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account_id,
                action="storage.upload_item.status_changed",
                entity_type="upload_item",
                entity_id=str(item.id),
                request_id=request_id,
                before=before,
                after=after,
                context={
                    "batch_id": str(batch.id),
                    "from_status": previous.value,
                    "to_status": target.value,
                    "failure_code": item.failure_code,
                    "before": before,
                    "after": after,
                },
            ),
        )
        return True

    def _derive_and_transition_batch(
        self,
        *,
        batch: UploadBatch,
        account_id: UUID,
        request_id: str,
    ) -> bool:
        target = self._derived_batch_status(batch)
        if batch.status is target:
            return False
        if batch.status in _TERMINAL_BATCH_STATUSES:
            return False
        if target in {UploadBatchStatus.BLOCKED, UploadBatchStatus.EXPIRED}:
            return self._transition_batch_once(
                batch=batch,
                target=target,
                account_id=account_id,
                request_id=request_id,
            )

        changed = False
        while batch.status is not target:
            try:
                next_status = _NEXT_BATCH_PROGRESS_STATUS[batch.status]
            except KeyError as error:
                raise UploadInvalidState() from error
            changed = (
                self._transition_batch_once(
                    batch=batch,
                    target=next_status,
                    account_id=account_id,
                    request_id=request_id,
                )
                or changed
            )
        return changed

    def _recover_expired_batch_after_refresh(
        self,
        *,
        batch: UploadBatch,
        account_id: UUID,
        request_id: str,
    ) -> bool:
        if batch.status is not UploadBatchStatus.EXPIRED:
            return False
        statuses = {item.status for item in batch.items}
        if UploadItemStatus.FAILED_INTEGRITY in statuses or statuses.intersection(
            {
                UploadItemStatus.EXPIRED,
                UploadItemStatus.CLEANUP_PENDING,
                UploadItemStatus.CLEANED,
            }
        ):
            return False
        return self._transition_batch_once(
            batch=batch,
            target=UploadBatchStatus.OPEN,
            account_id=account_id,
            request_id=request_id,
        )

    def _transition_batch_once(
        self,
        *,
        batch: UploadBatch,
        target: UploadBatchStatus,
        account_id: UUID,
        request_id: str,
    ) -> bool:
        previous = batch.status
        before = self._batch_audit_state(batch)
        if not transition_batch_status(batch, target):
            return False
        if target is UploadBatchStatus.CONFIRMED:
            batch.confirmed_at = datetime.now(UTC)
        after = self._batch_audit_state(batch)
        self._audit.append(
            self._session,
            AuditEventDraft(
                actor_id=account_id,
                action="storage.upload_batch.status_changed",
                entity_type="upload_batch",
                entity_id=str(batch.id),
                request_id=request_id,
                before=before,
                after=after,
                context={
                    "from_status": previous.value,
                    "to_status": target.value,
                },
            ),
        )
        return True

    @staticmethod
    def _derived_batch_status(batch: UploadBatch) -> UploadBatchStatus:
        statuses = {item.status for item in batch.items}
        if UploadItemStatus.FAILED_INTEGRITY in statuses:
            return UploadBatchStatus.BLOCKED
        if statuses == {UploadItemStatus.CONFIRMED}:
            return UploadBatchStatus.CONFIRMED
        if statuses.intersection(
            {
                UploadItemStatus.EXPIRED,
                UploadItemStatus.CLEANUP_PENDING,
                UploadItemStatus.CLEANED,
            }
        ):
            return UploadBatchStatus.EXPIRED
        if statuses <= {UploadItemStatus.UPLOADED, UploadItemStatus.CONFIRMED}:
            return UploadBatchStatus.READY_TO_CONFIRM
        if statuses.intersection({UploadItemStatus.UPLOADED, UploadItemStatus.CONFIRMED}):
            return UploadBatchStatus.PARTIALLY_UPLOADED
        return UploadBatchStatus.OPEN

    @staticmethod
    def _stable_result(status: UploadItemStatus) -> UploadItemResult | None:
        if status is UploadItemStatus.CONFIRMED:
            return "confirmed"
        if status is UploadItemStatus.FAILED_INTEGRITY:
            return "failed_integrity"
        return None

    @staticmethod
    def _item_audit_state(item: UploadItem) -> dict[str, object]:
        return {
            "status": item.status.value,
            "failure_code": item.failure_code,
            "confirmed": item.confirmed_at is not None,
        }

    @staticmethod
    def _batch_audit_state(batch: UploadBatch) -> dict[str, object]:
        return {
            "status": batch.status.value,
            "confirmed": batch.confirmed_at is not None,
        }

    @staticmethod
    def _batch_response(
        batch: UploadBatch,
        items: list[UploadItemPresignResponse],
    ) -> CreateUploadBatchResponse:
        return CreateUploadBatchResponse(
            batch_id=batch.id,
            snapshot_id=batch.snapshot_id,
            status=batch.status,
            cleanup_after=batch.cleanup_after,
            items=items,
        )
