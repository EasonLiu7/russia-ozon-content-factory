from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.sourcing.enums import (
    SourceIntakeItemStatus,
    SourceIntakeMode,
    SourceIntakeTaskStatus,
)
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


def _enum_type(enum_class: type[StrEnum]) -> Enum:
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=False,
        values_callable=lambda values: [item.value for item in values],
    )


class SourceIntakeTask(Base):
    __tablename__ = "source_intake_tasks"
    __table_args__ = (
        UniqueConstraint("account_id", "id", name="uq_source_intake_tasks_account_id"),
        UniqueConstraint(
            "account_id",
            "idempotency_key",
            name="uq_source_intake_tasks_account_idempotency",
        ),
        ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name="fk_source_intake_tasks_account",
            ondelete="RESTRICT",
        ),
        CheckConstraint("total_count >= 1", name="ck_source_intake_tasks_total_count"),
        CheckConstraint(
            "accepted_count >= 0 AND failed_count >= 0",
            name="ck_source_intake_tasks_counts",
        ),
        Index("ix_source_intake_tasks_account_created", "account_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id"),
        nullable=False,
        default=INTERNAL_ORGANIZATION_ID,
    )
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    mode: Mapped[SourceIntakeMode] = mapped_column(_enum_type(SourceIntakeMode), nullable=False)
    status: Mapped[SourceIntakeTaskStatus] = mapped_column(
        _enum_type(SourceIntakeTaskStatus), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, nullable=False)
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by_account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    items: Mapped[list["SourceIntakeItem"]] = relationship(
        back_populates="task", cascade="all, delete-orphan", order_by="SourceIntakeItem.position"
    )


class SourceIntakeItem(Base):
    __tablename__ = "source_intake_items"
    __table_args__ = (
        UniqueConstraint("task_id", "position", name="uq_source_intake_items_task_position"),
        ForeignKeyConstraint(
            ["account_id", "task_id"],
            ["source_intake_tasks.account_id", "source_intake_tasks.id"],
            name="fk_source_intake_items_account_task",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id"],
            ["source_products.account_id", "source_products.id"],
            name="fk_source_intake_items_account_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["account_id", "source_product_id", "snapshot_id"],
            [
                "capture_snapshots.account_id",
                "capture_snapshots.source_product_id",
                "capture_snapshots.id",
            ],
            name="fk_source_intake_items_account_snapshot",
            ondelete="RESTRICT",
        ),
        CheckConstraint("position >= 0", name="ck_source_intake_items_position"),
        CheckConstraint("row_version >= 1", name="ck_source_intake_items_row_version"),
        Index("ix_source_intake_items_task_status", "task_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    submitted_url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_platform: Mapped[str | None] = mapped_column(String(20), nullable=True)
    supplier_product_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[SourceIntakeItemStatus] = mapped_column(
        _enum_type(SourceIntakeItemStatus), nullable=False
    )
    source_product_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    snapshot_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    row_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    task: Mapped[SourceIntakeTask] = relationship(back_populates="items")

