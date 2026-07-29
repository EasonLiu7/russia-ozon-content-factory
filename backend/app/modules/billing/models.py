from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    event,
    func,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.billing.enums import (
    AiLedgerEntryKind,
    StorageCategory,
    SubscriptionStatus,
)


def _enum_type(enum_class: type[StrEnum]) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda values: [item.value for item in values],
    )


class OrganizationSubscription(Base):
    __tablename__ = "organization_subscriptions"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_organization_subscriptions_org"),
        CheckConstraint("amount_microunits >= 0", name="ck_subscription_amount_nonnegative"),
        CheckConstraint("length(price_version) > 0", name="ck_subscription_price_version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    plan_code: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[SubscriptionStatus] = mapped_column(
        _enum_type(SubscriptionStatus), nullable=False
    )
    price_version: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_microunits: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    current_period_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    current_period_ends_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AiWalletAccount(Base):
    __tablename__ = "ai_wallet_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_ai_wallet_accounts_org"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AiLedgerEntry(Base):
    __tablename__ = "ai_ledger_entries"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_ai_ledger_entries_org_idempotency",
        ),
        CheckConstraint("length(price_version) > 0", name="ck_ai_ledger_price_version"),
        Index("ix_ai_ledger_entries_org_created", "organization_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    wallet_account_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("ai_wallet_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    kind: Mapped[AiLedgerEntryKind] = mapped_column(
        _enum_type(AiLedgerEntryKind), nullable=False
    )
    amount_microunits: Mapped[int] = mapped_column(BigInteger, nullable=False)
    price_version: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    reference_type: Mapped[str] = mapped_column(String(80), nullable=False)
    reference_id: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StorageLedgerEntry(Base):
    __tablename__ = "storage_ledger_entries"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_storage_ledger_entries_org_idempotency",
        ),
        CheckConstraint("byte_seconds >= 0", name="ck_storage_ledger_byte_seconds"),
        CheckConstraint("length(price_version) > 0", name="ck_storage_ledger_price_version"),
        Index("ix_storage_ledger_entries_org_created", "organization_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    category: Mapped[StorageCategory] = mapped_column(
        _enum_type(StorageCategory), nullable=False
    )
    byte_seconds: Mapped[int] = mapped_column(BigInteger, nullable=False)
    price_version: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    object_reference: Mapped[str] = mapped_column(String(300), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ImmutableLedgerEntry(RuntimeError):
    pass


class ImmutablePriceSnapshot(RuntimeError):
    pass


def _reject_ledger_mutation(
    _mapper: object, _connection: object, _target: object
) -> None:
    raise ImmutableLedgerEntry("ledger history is append-only")


for _model in (AiLedgerEntry, StorageLedgerEntry):
    event.listen(_model, "before_update", _reject_ledger_mutation)
    event.listen(_model, "before_delete", _reject_ledger_mutation)


@event.listens_for(OrganizationSubscription, "before_update")
def _protect_subscription_price(
    _mapper: object, _connection: object, target: OrganizationSubscription
) -> None:
    state = inspect(target)
    for field in ("price_version", "amount_microunits", "currency"):
        if state.attrs[field].history.has_changes():
            raise ImmutablePriceSnapshot("subscription price snapshot is immutable")
