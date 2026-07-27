from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast
from uuid import UUID

from sqlalchemy import Select, and_, case, select, update
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session

from app.modules.catalog.models import CaptureSnapshot, SnapshotSku, Sku, SourceProduct
from app.modules.catalog.types import SnapshotStatus
from app.modules.production.models import ProductionConfigCommand, SkuProductionConfig


@dataclass(frozen=True, slots=True)
class SkuContext:
    product: SourceProduct
    sku: Sku
    snapshot: CaptureSnapshot | None
    snapshot_sku: SnapshotSku | None
    config: SkuProductionConfig | None


class ProductionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def product_skus(
        self, *, account_id: UUID, source_product_id: UUID
    ) -> list[SkuContext]:
        statement = self._context_statement(
            account_id=account_id,
            source_product_id=source_product_id,
        ).order_by(
            case((SnapshotSku.id.is_(None), 1), else_=0),
            SnapshotSku.id,
            Sku.id,
        )
        return [self._context_from_row(row) for row in self._session.execute(statement)]

    def sku_context(
        self, *, account_id: UUID, sku_id: UUID, for_update: bool
    ) -> SkuContext | None:
        if for_update:
            locked_sku_id = self._session.scalar(
                select(Sku.id)
                .where(
                    Sku.account_id == account_id,
                    Sku.id == sku_id,
                )
                .with_for_update(of=Sku)
            )
            if locked_sku_id is None:
                return None
        statement = self._context_statement(account_id=account_id).where(Sku.id == sku_id)
        row = self._session.execute(statement).one_or_none()
        return None if row is None else self._context_from_row(row)

    def config_by_sku(
        self, *, account_id: UUID, sku_id: UUID
    ) -> SkuProductionConfig | None:
        return self._session.scalar(
            select(SkuProductionConfig).where(
                SkuProductionConfig.account_id == account_id,
                SkuProductionConfig.sku_id == sku_id,
            )
        )

    def create_config(self, config: SkuProductionConfig) -> SkuProductionConfig:
        self._session.add(config)
        return config

    def compare_and_swap_config(
        self,
        *,
        account_id: UUID,
        sku_id: UUID,
        expected_version: int,
        values: Mapping[str, object],
    ) -> SkuProductionConfig | None:
        return self._session.scalar(
            update(SkuProductionConfig)
            .where(
                SkuProductionConfig.account_id == account_id,
                SkuProductionConfig.sku_id == sku_id,
                SkuProductionConfig.row_version == expected_version,
            )
            .values(
                selection_status=values["selection_status"],
                main_count=values["main_count"],
                scene_count=values["scene_count"],
                benefit_count=values["benefit_count"],
                dimension_count=values["dimension_count"],
                usage_count=values["usage_count"],
                package_count=values["package_count"],
                comparison_count=values["comparison_count"],
                insufficient_reason=values["insufficient_reason"],
                dimension_evidence_snapshot_id=values["dimension_evidence_snapshot_id"],
                dimension_evidence_digest=values["dimension_evidence_digest"],
                row_version=SkuProductionConfig.row_version + 1,
            )
            .returning(SkuProductionConfig)
        )

    def command_by_key(
        self, *, account_id: UUID, idempotency_key: str
    ) -> ProductionConfigCommand | None:
        return self._session.scalar(
            select(ProductionConfigCommand).where(
                ProductionConfigCommand.account_id == account_id,
                ProductionConfigCommand.idempotency_key == idempotency_key,
            )
        )

    def reserve_command(
        self,
        *,
        account_id: UUID,
        idempotency_key: str,
        operation: str,
        request_digest: str,
    ) -> ProductionConfigCommand:
        command = ProductionConfigCommand(
            account_id=account_id,
            idempotency_key=idempotency_key,
            operation=operation,
            request_digest=request_digest,
            response_json={"status": "RESERVED"},
        )
        self._session.add(command)
        self._session.flush()
        return command

    def finalize_command(
        self, *, account_id: UUID, command_id: UUID, response_json: Mapping[str, object]
    ) -> ProductionConfigCommand:
        command = self._session.scalar(
            select(ProductionConfigCommand).where(
                ProductionConfigCommand.account_id == account_id,
                ProductionConfigCommand.id == command_id,
            )
        )
        if command is None:
            raise LookupError("production command does not exist")
        command.response_json = dict(response_json)
        return command

    @staticmethod
    def _context_from_row(
        row: Row[
            tuple[
                SourceProduct,
                Sku,
                CaptureSnapshot | None,
                SnapshotSku | None,
                SkuProductionConfig | None,
            ]
        ],
    ) -> SkuContext:
        return SkuContext(*row._t)

    @staticmethod
    def _context_statement(
        *, account_id: UUID, source_product_id: UUID | None = None
    ) -> Select[
        tuple[
            SourceProduct,
            Sku,
            CaptureSnapshot | None,
            SnapshotSku | None,
            SkuProductionConfig | None,
        ]
    ]:
        statement = (
            select(SourceProduct, Sku, CaptureSnapshot, SnapshotSku, SkuProductionConfig)
            .join(
                Sku,
                and_(
                    Sku.account_id == account_id,
                    Sku.source_product_id == SourceProduct.id,
                    SourceProduct.account_id == account_id,
                ),
            )
            .outerjoin(
                CaptureSnapshot,
                and_(
                    CaptureSnapshot.id == Sku.last_seen_snapshot_id,
                    CaptureSnapshot.account_id == account_id,
                    CaptureSnapshot.source_product_id == Sku.source_product_id,
                    CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
                ),
            )
            .outerjoin(
                SnapshotSku,
                and_(
                    SnapshotSku.account_id == account_id,
                    SnapshotSku.source_product_id == Sku.source_product_id,
                    SnapshotSku.snapshot_id == CaptureSnapshot.id,
                    SnapshotSku.sku_id == Sku.id,
                ),
            )
            .outerjoin(
                SkuProductionConfig,
                and_(
                    SkuProductionConfig.account_id == account_id,
                    SkuProductionConfig.source_product_id == Sku.source_product_id,
                    SkuProductionConfig.sku_id == Sku.id,
                ),
            )
            .where(
                SourceProduct.account_id == account_id,
                Sku.account_id == account_id,
            )
        )
        if source_product_id is not None:
            statement = statement.where(
                SourceProduct.id == source_product_id,
                Sku.source_product_id == source_product_id,
            )
        return cast(
            Select[
                tuple[
                    SourceProduct,
                    Sku,
                    CaptureSnapshot | None,
                    SnapshotSku | None,
                    SkuProductionConfig | None,
                ]
            ],
            statement,
        )
