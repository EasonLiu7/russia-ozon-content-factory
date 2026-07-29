from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.billing.enums import StorageCategory
from app.modules.billing.models import (
    AiLedgerEntry,
    AiWalletAccount,
    OrganizationSubscription,
    StorageLedgerEntry,
)


class BillingRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def subscription(self, organization_id: UUID) -> OrganizationSubscription | None:
        return self._session.scalar(
            select(OrganizationSubscription).where(
                OrganizationSubscription.organization_id == organization_id
            )
        )

    def wallet(self, organization_id: UUID) -> AiWalletAccount | None:
        return self._session.scalar(
            select(AiWalletAccount).where(
                AiWalletAccount.organization_id == organization_id
            )
        )

    def ai_entries(self, organization_id: UUID) -> list[AiLedgerEntry]:
        return list(
            self._session.scalars(
                select(AiLedgerEntry)
                .where(AiLedgerEntry.organization_id == organization_id)
                .order_by(AiLedgerEntry.created_at.desc(), AiLedgerEntry.id)
            )
        )

    def ai_entry_by_key(
        self, organization_id: UUID, idempotency_key: str
    ) -> AiLedgerEntry | None:
        return self._session.scalar(
            select(AiLedgerEntry).where(
                AiLedgerEntry.organization_id == organization_id,
                AiLedgerEntry.idempotency_key == idempotency_key,
            )
        )

    def ai_balance(self, organization_id: UUID) -> int:
        return int(
            self._session.scalar(
                select(func.coalesce(func.sum(AiLedgerEntry.amount_microunits), 0)).where(
                    AiLedgerEntry.organization_id == organization_id
                )
            )
            or 0
        )

    def storage_entries(self, organization_id: UUID) -> list[StorageLedgerEntry]:
        return list(
            self._session.scalars(
                select(StorageLedgerEntry)
                .where(StorageLedgerEntry.organization_id == organization_id)
                .order_by(StorageLedgerEntry.recorded_at.desc(), StorageLedgerEntry.id)
            )
        )

    def storage_entry_by_key(
        self, organization_id: UUID, idempotency_key: str
    ) -> StorageLedgerEntry | None:
        return self._session.scalar(
            select(StorageLedgerEntry).where(
                StorageLedgerEntry.organization_id == organization_id,
                StorageLedgerEntry.idempotency_key == idempotency_key,
            )
        )

    def storage_by_category(
        self, organization_id: UUID
    ) -> dict[StorageCategory, int]:
        rows = self._session.execute(
            select(
                StorageLedgerEntry.category,
                func.sum(StorageLedgerEntry.byte_seconds),
            )
            .where(StorageLedgerEntry.organization_id == organization_id)
            .group_by(StorageLedgerEntry.category)
        )
        return {category: int(total) for category, total in rows}
