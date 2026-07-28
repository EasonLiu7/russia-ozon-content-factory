from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.billing.enums import AiLedgerEntryKind, StorageCategory
from app.modules.billing.models import AiLedgerEntry, StorageLedgerEntry
from app.modules.billing.repository import BillingRepository
from app.modules.billing.schemas import (
    AiLedgerEntryView,
    AiResourceProjection,
    BillingOverview,
    StorageLedgerEntryView,
    StorageResourceProjection,
    SubscriptionView,
)


class BillingResourceNotFound(LookupError):
    pass


class BillingIdempotencyConflict(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class AppendAiEntry:
    kind: AiLedgerEntryKind
    amount_microunits: int
    price_version: str
    idempotency_key: str
    reference_type: str
    reference_id: str


@dataclass(frozen=True, slots=True)
class AppendStorageEntry:
    category: StorageCategory
    byte_seconds: int
    price_version: str
    idempotency_key: str
    object_reference: str
    recorded_at: datetime


class BillingService:
    def __init__(self, session: Session, repository: BillingRepository) -> None:
        self._session = session
        self._repository = repository

    def overview(self, organization_id: UUID) -> BillingOverview:
        subscription = self._repository.subscription(organization_id)
        wallet = self._repository.wallet(organization_id)
        if subscription is None or wallet is None:
            raise BillingResourceNotFound
        ai_entries = self._repository.ai_entries(organization_id)
        storage_entries = self._repository.storage_entries(organization_id)
        by_category = {
            category: 0 for category in StorageCategory
        } | self._repository.storage_by_category(organization_id)
        return BillingOverview(
            organization_id=organization_id,
            subscription=SubscriptionView(
                plan_code=subscription.plan_code,
                status=subscription.status,
                price_version=subscription.price_version,
                amount_microunits=subscription.amount_microunits,
                currency=subscription.currency,
                current_period_started_at=subscription.current_period_started_at,
                current_period_ends_at=subscription.current_period_ends_at,
            ),
            ai_resource=AiResourceProjection(
                currency=wallet.currency,
                balance_microunits=self._repository.ai_balance(organization_id),
                entries=[
                    AiLedgerEntryView(
                        id=item.id,
                        kind=item.kind,
                        amount_microunits=item.amount_microunits,
                        price_version=item.price_version,
                        reference_type=item.reference_type,
                        reference_id=item.reference_id,
                        created_at=item.created_at,
                    )
                    for item in ai_entries
                ],
            ),
            storage_resource=StorageResourceProjection(
                total_byte_seconds=sum(by_category.values()),
                by_category=by_category,
                entries=[
                    StorageLedgerEntryView(
                        id=item.id,
                        category=item.category,
                        byte_seconds=item.byte_seconds,
                        price_version=item.price_version,
                        object_reference=item.object_reference,
                        recorded_at=item.recorded_at,
                    )
                    for item in storage_entries
                ],
            ),
        )

    def append_ai_entry(
        self, organization_id: UUID, command: AppendAiEntry
    ) -> AiLedgerEntry:
        wallet = self._repository.wallet(organization_id)
        if wallet is None:
            raise BillingResourceNotFound
        existing = self._repository.ai_entry_by_key(
            organization_id, command.idempotency_key
        )
        if existing is not None:
            self._require_same_ai(existing, command)
            return existing
        entry = AiLedgerEntry(
            id=uuid4(),
            organization_id=organization_id,
            wallet_account_id=wallet.id,
            kind=command.kind,
            amount_microunits=command.amount_microunits,
            price_version=command.price_version,
            idempotency_key=command.idempotency_key,
            reference_type=command.reference_type,
            reference_id=command.reference_id,
        )
        try:
            with self._session.begin_nested():
                self._session.add(entry)
                self._session.flush()
        except IntegrityError:
            winner = self._repository.ai_entry_by_key(
                organization_id, command.idempotency_key
            )
            if winner is None:
                raise
            self._require_same_ai(winner, command)
            return winner
        return entry

    def append_storage_entry(
        self, organization_id: UUID, command: AppendStorageEntry
    ) -> StorageLedgerEntry:
        existing = self._repository.storage_entry_by_key(
            organization_id, command.idempotency_key
        )
        if existing is not None:
            self._require_same_storage(existing, command)
            return existing
        entry = StorageLedgerEntry(
            id=uuid4(),
            organization_id=organization_id,
            category=command.category,
            byte_seconds=command.byte_seconds,
            price_version=command.price_version,
            idempotency_key=command.idempotency_key,
            object_reference=command.object_reference,
            recorded_at=command.recorded_at,
        )
        try:
            with self._session.begin_nested():
                self._session.add(entry)
                self._session.flush()
        except IntegrityError:
            winner = self._repository.storage_entry_by_key(
                organization_id, command.idempotency_key
            )
            if winner is None:
                raise
            self._require_same_storage(winner, command)
            return winner
        return entry

    @staticmethod
    def _require_same_ai(entry: AiLedgerEntry, command: AppendAiEntry) -> None:
        if (
            entry.kind,
            entry.amount_microunits,
            entry.price_version,
            entry.reference_type,
            entry.reference_id,
        ) != (
            command.kind,
            command.amount_microunits,
            command.price_version,
            command.reference_type,
            command.reference_id,
        ):
            raise BillingIdempotencyConflict

    @staticmethod
    def _require_same_storage(
        entry: StorageLedgerEntry, command: AppendStorageEntry
    ) -> None:
        if (
            entry.category,
            entry.byte_seconds,
            entry.price_version,
            entry.object_reference,
            entry.recorded_at,
        ) != (
            command.category,
            command.byte_seconds,
            command.price_version,
            command.object_reference,
            command.recorded_at,
        ):
            raise BillingIdempotencyConflict
