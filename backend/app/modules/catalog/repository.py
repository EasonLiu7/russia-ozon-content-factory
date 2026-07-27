from __future__ import annotations

from uuid import UUID

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.modules.catalog.models import (
    Asset,
    CatalogCorrection,
    CaptureAttempt,
    CaptureSnapshot,
    SnapshotSku,
    SnapshotSkuAsset,
    Sku,
    SkuIdentityCandidate,
    SourceProduct,
)
from app.modules.catalog.types import (
    CandidateStatus,
    CatalogErrorCode,
    CorrectionDecisionType,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)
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

    def attempt_by_upload_batch(
        self, *, account_id: UUID, upload_batch_id: UUID, for_update: bool
    ) -> CaptureAttempt | None:
        statement = select(CaptureAttempt).where(
            CaptureAttempt.account_id == account_id,
            CaptureAttempt.upload_batch_id == upload_batch_id,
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

    def skus_for_product(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        for_update: bool = False,
    ) -> list[Sku]:
        statement = (
            select(Sku)
            .where(
                Sku.account_id == account_id,
                Sku.source_product_id == source_product_id,
            )
            .order_by(Sku.id)
        )
        if for_update:
            statement = statement.with_for_update()
        return list(self._session.scalars(statement).all())

    def snapshot_sku_attribute_digests_for_product(
        self, *, account_id: UUID, source_product_id: UUID
    ) -> dict[UUID, str]:
        rows = self._session.execute(
            select(SnapshotSku.sku_id, SnapshotSku.attributes_digest)
            .join(
                Sku,
                (Sku.id == SnapshotSku.sku_id)
                & (Sku.last_seen_snapshot_id == SnapshotSku.snapshot_id),
            )
            .join(CaptureSnapshot, CaptureSnapshot.id == SnapshotSku.snapshot_id)
            .where(
                Sku.account_id == account_id,
                Sku.source_product_id == source_product_id,
                SnapshotSku.account_id == account_id,
                SnapshotSku.source_product_id == source_product_id,
                CaptureSnapshot.account_id == account_id,
                CaptureSnapshot.source_product_id == source_product_id,
                CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
            )
        )
        return {sku_id: digest for sku_id, digest in rows}

    def update_sku_lifecycle(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        sku_id: UUID,
        expected_row_version: int,
        new_status: SkuLifecycleStatus,
        last_seen_snapshot_id: UUID | None,
    ) -> Sku:
        updated = self._session.scalar(
            update(Sku)
            .where(
                Sku.id == sku_id,
                Sku.account_id == account_id,
                Sku.source_product_id == source_product_id,
                Sku.row_version == expected_row_version,
            )
            .values(
                lifecycle_status=new_status,
                last_seen_snapshot_id=last_seen_snapshot_id,
                row_version=Sku.row_version + 1,
            )
            .returning(Sku)
        )
        if updated is None:
            from app.modules.catalog.service import CatalogServiceError

            raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)
        return updated

    def identity_candidate_for_snapshot_pair(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        candidate_sku_id: UUID,
        existing_sku_id: UUID,
        for_update: bool = False,
    ) -> SkuIdentityCandidate | None:
        statement = select(SkuIdentityCandidate).where(
            SkuIdentityCandidate.account_id == account_id,
            SkuIdentityCandidate.source_product_id == source_product_id,
            SkuIdentityCandidate.snapshot_id == snapshot_id,
            SkuIdentityCandidate.candidate_sku_id == candidate_sku_id,
            SkuIdentityCandidate.existing_sku_id == existing_sku_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def update_identity_candidate_decision(
        self,
        *,
        candidate_id: UUID,
        expected_status: CandidateStatus,
        new_status: CandidateStatus,
        decided_by_account_id: UUID | None,
        decided_at: datetime | None,
    ) -> None:
        result = self._session.execute(
            update(SkuIdentityCandidate)
            .where(
                SkuIdentityCandidate.id == candidate_id,
                SkuIdentityCandidate.status == expected_status,
            )
            .values(
                status=new_status,
                decided_by_account_id=decided_by_account_id,
                decided_at=decided_at,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            from app.modules.catalog.service import CatalogServiceError

            raise CatalogServiceError(CatalogErrorCode.VERSION_CONFLICT)

    def snapshot_by_id(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        for_update: bool = False,
    ) -> CaptureSnapshot | None:
        statement = select(CaptureSnapshot).where(
            CaptureSnapshot.id == snapshot_id,
            CaptureSnapshot.account_id == account_id,
            CaptureSnapshot.source_product_id == source_product_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def sku_by_id(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        sku_id: UUID,
        for_update: bool = False,
    ) -> Sku | None:
        statement = select(Sku).where(
            Sku.id == sku_id,
            Sku.account_id == account_id,
            Sku.source_product_id == source_product_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def asset_by_id(
        self,
        *,
        account_id: UUID,
        snapshot_id: UUID,
        asset_id: UUID,
        for_update: bool = False,
    ) -> Asset | None:
        statement = select(Asset).where(
            Asset.id == asset_id,
            Asset.account_id == account_id,
            Asset.snapshot_id == snapshot_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def correction_by_id(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        correction_id: UUID,
        for_update: bool = False,
    ) -> CatalogCorrection | None:
        statement = select(CatalogCorrection).where(
            CatalogCorrection.id == correction_id,
            CatalogCorrection.account_id == account_id,
            CatalogCorrection.source_product_id == source_product_id,
            CatalogCorrection.snapshot_id == snapshot_id,
        )
        if for_update:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def corrections_for_snapshot(
        self, *, account_id: UUID, source_product_id: UUID, snapshot_id: UUID
    ) -> list[CatalogCorrection]:
        return list(
            self._session.scalars(
                select(CatalogCorrection)
                .where(
                    CatalogCorrection.account_id == account_id,
                    CatalogCorrection.source_product_id == source_product_id,
                    CatalogCorrection.snapshot_id == snapshot_id,
                )
                .order_by(CatalogCorrection.event_order)
            ).all()
        )

    def corrections_for_product(
        self, *, account_id: UUID, source_product_id: UUID
    ) -> list[CatalogCorrection]:
        return list(
            self._session.scalars(
                select(CatalogCorrection)
                .where(
                    CatalogCorrection.account_id == account_id,
                    CatalogCorrection.source_product_id == source_product_id,
                )
                .order_by(CatalogCorrection.event_order)
            ).all()
        )

    def next_sqlite_correction_event_order(self) -> int:
        maximum = self._session.scalar(select(func.max(CatalogCorrection.event_order)))
        return (maximum or 0) + 1

    def revocation_for_correction(
        self,
        *,
        account_id: UUID,
        source_product_id: UUID,
        snapshot_id: UUID,
        correction_id: UUID,
    ) -> CatalogCorrection | None:
        return self._session.scalar(
            select(CatalogCorrection).where(
                CatalogCorrection.account_id == account_id,
                CatalogCorrection.source_product_id == source_product_id,
                CatalogCorrection.snapshot_id == snapshot_id,
                CatalogCorrection.decision_type == CorrectionDecisionType.CORRECTION_REVOKE,
                CatalogCorrection.supersedes_id == correction_id,
            )
        )

    def snapshot_skus_for_snapshot(
        self, *, account_id: UUID, source_product_id: UUID, snapshot_id: UUID
    ) -> list[SnapshotSku]:
        return list(
            self._session.scalars(
                select(SnapshotSku).where(
                    SnapshotSku.account_id == account_id,
                    SnapshotSku.source_product_id == source_product_id,
                    SnapshotSku.snapshot_id == snapshot_id,
                )
            ).all()
        )

    def assets_for_snapshot(
        self, *, account_id: UUID, snapshot_id: UUID
    ) -> list[Asset]:
        return list(
            self._session.scalars(
                select(Asset).where(
                    Asset.account_id == account_id,
                    Asset.snapshot_id == snapshot_id,
                )
            ).all()
        )

    def source_mappings_for_snapshot(
        self, *, account_id: UUID, snapshot_id: UUID
    ) -> list[SnapshotSkuAsset]:
        return list(
            self._session.scalars(
                select(SnapshotSkuAsset).where(
                    SnapshotSkuAsset.account_id == account_id,
                    SnapshotSkuAsset.snapshot_id == snapshot_id,
                )
            ).all()
        )
