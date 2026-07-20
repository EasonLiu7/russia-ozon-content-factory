from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.catalog.models import CaptureAttempt, CaptureSnapshot, Sku, SourceProduct
from app.modules.catalog.types import SkuIdentityKind
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)


class CatalogRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def source_product_by_identity(
        self,
        *,
        account_id: UUID,
        source_platform: str,
        supplier_product_id: str,
        for_update: bool = False,
    ) -> SourceProduct | None:
        statement = select(SourceProduct).where(
            SourceProduct.account_id == account_id,
            SourceProduct.source_platform == source_platform,
            SourceProduct.supplier_product_id == supplier_product_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def source_product_by_id(
        self, *, account_id: UUID, source_product_id: UUID, for_update: bool = False
    ) -> SourceProduct | None:
        statement = select(SourceProduct).where(
            SourceProduct.account_id == account_id,
            SourceProduct.id == source_product_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def attempt_by_id(
        self, *, account_id: UUID, attempt_id: UUID, for_update: bool = False
    ) -> CaptureAttempt | None:
        statement = select(CaptureAttempt).where(
            CaptureAttempt.account_id == account_id,
            CaptureAttempt.id == attempt_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def snapshot_by_semantic_digest(
        self, *, account_id: UUID, source_product_id: UUID, semantic_digest: str
    ) -> CaptureSnapshot | None:
        return self._session.scalar(
            select(CaptureSnapshot).where(
                CaptureSnapshot.account_id == account_id,
                CaptureSnapshot.source_product_id == source_product_id,
                CaptureSnapshot.semantic_digest == semantic_digest,
            )
        )

    def upload_batch_by_id(
        self,
        *,
        account_id: UUID,
        upload_batch_id: UUID,
        for_update: bool = False,
    ) -> UploadBatch | None:
        statement = select(UploadBatch).where(
            UploadBatch.account_id == account_id,
            UploadBatch.id == upload_batch_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def confirmed_upload_items(
        self, *, account_id: UUID, upload_batch_id: UUID
    ) -> tuple[UploadBatch, list[UploadItem]] | None:
        batch = self.upload_batch_by_id(
            account_id=account_id,
            upload_batch_id=upload_batch_id,
            for_update=True,
        )
        if batch is None or batch.status is not UploadBatchStatus.CONFIRMED:
            return None
        items = list(
            self._session.scalars(
                select(UploadItem)
                .where(UploadItem.batch_id == batch.id)
                .order_by(UploadItem.client_id)
                .with_for_update()
            ).all()
        )
        if len(items) != batch.item_count or any(
            item.status is not UploadItemStatus.CONFIRMED for item in items
        ):
            return None
        return batch, items

    def sku_by_supplier_id(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        supplier_sku_id: str,
        for_update: bool = False,
    ) -> Sku | None:
        statement = select(Sku).where(
            Sku.account_id == account_id,
            Sku.source_product_id == source_product_id,
            Sku.supplier_sku_id == supplier_sku_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def sku_by_attribute_digest(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        attributes_digest: str,
        for_update: bool = False,
    ) -> Sku | None:
        statement = select(Sku).where(
            Sku.account_id == account_id,
            Sku.source_product_id == source_product_id,
            Sku.identity_kind == SkuIdentityKind.ATTRIBUTE_DIGEST,
            Sku.identity_value == attributes_digest,
            Sku.supplier_sku_id.is_(None),
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)
