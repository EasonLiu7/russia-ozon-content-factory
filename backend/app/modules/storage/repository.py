from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem, UploadItemStatus


class UploadBatchRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def by_account_and_idempotency_key(
        self, *, account_id: UUID, idempotency_key: str
    ) -> UploadBatch | None:
        statement = (
            select(UploadBatch)
            .options(selectinload(UploadBatch.items))
            .where(
                UploadBatch.account_id == account_id,
                UploadBatch.idempotency_key == idempotency_key,
            )
        )
        return self._session.execute(statement).scalar_one_or_none()

    def by_id_for_account(
        self, *, batch_id: UUID, account_id: UUID, for_update: bool = False
    ) -> UploadBatch | None:
        statement = (
            select(UploadBatch)
            .options(selectinload(UploadBatch.items))
            .where(UploadBatch.id == batch_id, UploadBatch.account_id == account_id)
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.execute(statement).scalar_one_or_none()

    def pending_bytes_for_account(self, *, account_id: UUID) -> int:
        statement = select(func.coalesce(func.sum(UploadBatch.total_byte_size), 0)).where(
            UploadBatch.account_id == account_id,
            UploadBatch.status != UploadBatchStatus.CONFIRMED,
        )
        return int(self._session.scalar(statement) or 0)

    def expired_items_for_cleanup(self, *, now: datetime, limit: int) -> Sequence[UploadItem]:
        if limit <= 0:
            return ()
        statement = (
            select(UploadItem)
            .join(UploadItem.batch)
            .where(
                UploadBatch.cleanup_after <= now,
                UploadItem.status.not_in(
                    (
                        UploadItemStatus.CONFIRMED,
                        UploadItemStatus.CLEANUP_PENDING,
                        UploadItemStatus.CLEANED,
                    )
                ),
            )
            .order_by(UploadBatch.cleanup_after, UploadItem.created_at, UploadItem.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        return self._session.scalars(statement).all()
