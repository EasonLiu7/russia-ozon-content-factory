from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.catalog.models import CaptureSnapshot, SourceProduct
from app.modules.catalog.types import SnapshotStatus
from app.modules.sourcing.enums import (
    SourceIntakeItemStatus,
    SourceIntakeMode,
    SourceIntakeTaskStatus,
)
from app.modules.sourcing.models import SourceIntakeItem, SourceIntakeTask
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


_OFFER_PATTERN = re.compile(r"^https://detail\.1688\.com/offer/([0-9]+)\.html(?:[?#].*)?$")


class SourceIntakeError(RuntimeError):
    def __init__(self, code: str, *, current_version: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.current_version = current_version


@dataclass(frozen=True, slots=True)
class SourceIntakeItemView:
    id: UUID
    position: int
    submitted_url: str
    canonical_url: str | None
    source_platform: str | None
    supplier_product_id: str | None
    status: SourceIntakeItemStatus
    source_product_id: UUID | None
    snapshot_id: UUID | None
    failure_code: str | None
    row_version: int


@dataclass(frozen=True, slots=True)
class SourceIntakeTaskView:
    id: UUID
    mode: SourceIntakeMode
    status: SourceIntakeTaskStatus
    total_count: int
    accepted_count: int
    failed_count: int
    items: tuple[SourceIntakeItemView, ...]


class SourceIntakeService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        audit_service: AuditService | None = None,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
    ) -> None:
        self._session_factory = session_factory
        self._audit = audit_service or AuditService()
        self._organization_id = organization_id

    def create_link_task(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        idempotency_key: str,
        request_id: str,
        source_urls: tuple[str, ...],
    ) -> SourceIntakeTaskView:
        if not source_urls or len(source_urls) > 500:
            raise SourceIntakeError("SOURCE_URL_COUNT_INVALID")
        request_digest = _digest({"source_urls": list(source_urls)})
        with self._session_factory() as session, session.begin():
            replay = session.scalar(
                select(SourceIntakeTask)
                .options(selectinload(SourceIntakeTask.items))
                .where(
                    SourceIntakeTask.account_id == account_id,
                    SourceIntakeTask.idempotency_key == idempotency_key,
                )
            )
            if replay is not None:
                if replay.request_digest != request_digest:
                    raise SourceIntakeError("SOURCE_IDEMPOTENCY_KEY_REUSED")
                return _task_view(replay)

            task = SourceIntakeTask(
                organization_id=self._organization_id,
                account_id=account_id,
                mode=SourceIntakeMode.LINKS,
                status=SourceIntakeTaskStatus.WAITING_EXECUTOR,
                idempotency_key=idempotency_key,
                request_digest=request_digest,
                total_count=len(source_urls),
                accepted_count=0,
                failed_count=0,
                created_by_account_id=actor_id,
            )
            session.add(task)
            seen: set[str] = set()
            for position, submitted_url in enumerate(source_urls):
                parsed = _parse_1688_offer(submitted_url.strip())
                if parsed is None:
                    task.items.append(
                        SourceIntakeItem(
                            account_id=account_id,
                            position=position,
                            submitted_url=submitted_url,
                            status=SourceIntakeItemStatus.FAILED,
                            failure_code="SOURCE_URL_UNSUPPORTED",
                        )
                    )
                    continue
                supplier_id, canonical_url = parsed
                if canonical_url in seen:
                    task.items.append(
                        SourceIntakeItem(
                            account_id=account_id,
                            position=position,
                            submitted_url=submitted_url,
                            canonical_url=canonical_url,
                            source_platform="1688",
                            supplier_product_id=supplier_id,
                            status=SourceIntakeItemStatus.DUPLICATE,
                        )
                    )
                    continue
                seen.add(canonical_url)
                product = session.scalar(
                    select(SourceProduct).where(
                        SourceProduct.account_id == account_id,
                        SourceProduct.source_platform == "1688",
                        SourceProduct.supplier_product_id == supplier_id,
                    )
                )
                if product is None:
                    product = SourceProduct(
                        organization_id=self._organization_id,
                        account_id=account_id,
                        source_platform="1688",
                        supplier_product_id=supplier_id,
                        canonical_product_url=canonical_url,
                    )
                    session.add(product)
                    session.flush()
                task.items.append(
                    SourceIntakeItem(
                        account_id=account_id,
                        position=position,
                        submitted_url=submitted_url,
                        canonical_url=canonical_url,
                        source_platform="1688",
                        supplier_product_id=supplier_id,
                        status=SourceIntakeItemStatus.WAITING_EXECUTOR,
                        source_product_id=product.id,
                    )
                )
            _refresh_counts(task)
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="sourcing.intake_created",
                    entity_type="source_intake_task",
                    entity_id=str(task.id),
                    request_id=request_id,
                    before=None,
                    after={"status": task.status.value, "total_count": task.total_count},
                    context={"mode": task.mode.value},
                ),
            )
            return _task_view(task)

    def list_tasks(self, *, account_id: UUID) -> tuple[SourceIntakeTaskView, ...]:
        with self._session_factory() as session:
            tasks = session.scalars(
                select(SourceIntakeTask)
                .options(selectinload(SourceIntakeTask.items))
                .where(SourceIntakeTask.account_id == account_id)
                .order_by(SourceIntakeTask.created_at.desc())
            ).all()
            return tuple(_task_view(task) for task in tasks)

    def get_task(self, *, account_id: UUID, task_id: UUID) -> SourceIntakeTaskView:
        with self._session_factory() as session:
            task = self._find_task(session, account_id=account_id, task_id=task_id)
            return _task_view(task)

    def attach_snapshot(
        self,
        *,
        account_id: UUID,
        actor_id: UUID,
        task_id: UUID,
        item_id: UUID,
        snapshot_id: UUID,
        expected_version: int,
        request_id: str,
    ) -> SourceIntakeTaskView:
        with self._session_factory() as session, session.begin():
            task = self._find_task(session, account_id=account_id, task_id=task_id)
            item = next((value for value in task.items if value.id == item_id), None)
            if item is None:
                raise SourceIntakeError("SOURCE_ITEM_NOT_FOUND")
            if item.row_version != expected_version:
                raise SourceIntakeError(
                    "SOURCE_ITEM_VERSION_CONFLICT", current_version=item.row_version
                )
            if item.status != SourceIntakeItemStatus.WAITING_EXECUTOR:
                raise SourceIntakeError("SOURCE_ITEM_NOT_WAITING")
            snapshot = session.scalar(
                select(CaptureSnapshot).where(
                    CaptureSnapshot.account_id == account_id,
                    CaptureSnapshot.id == snapshot_id,
                    CaptureSnapshot.source_product_id == item.source_product_id,
                    CaptureSnapshot.status == SnapshotStatus.CONFIRMED,
                )
            )
            if snapshot is None:
                raise SourceIntakeError("SOURCE_SNAPSHOT_NOT_CONFIRMED")
            already_used = session.scalar(
                select(SourceIntakeItem.id).where(
                    SourceIntakeItem.account_id == account_id,
                    SourceIntakeItem.snapshot_id == snapshot_id,
                    SourceIntakeItem.id != item.id,
                )
            )
            before = item.status.value
            item.snapshot_id = snapshot_id
            item.status = (
                SourceIntakeItemStatus.REUSED
                if already_used is not None
                else SourceIntakeItemStatus.ACCEPTED
            )
            item.failure_code = None
            item.row_version += 1
            _refresh_counts(task)
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=actor_id,
                    action="sourcing.snapshot_attached",
                    entity_type="source_intake_item",
                    entity_id=str(item.id),
                    request_id=request_id,
                    before={"status": before},
                    after={"status": item.status.value, "snapshot_id": str(snapshot_id)},
                    context={"task_id": str(task.id)},
                ),
            )
            session.flush()
            return _task_view(task)

    def _find_task(
        self, session: Session, *, account_id: UUID, task_id: UUID
    ) -> SourceIntakeTask:
        task = session.scalar(
            select(SourceIntakeTask)
            .options(selectinload(SourceIntakeTask.items))
            .where(
                SourceIntakeTask.account_id == account_id,
                SourceIntakeTask.id == task_id,
            )
        )
        if task is None:
            raise SourceIntakeError("SOURCE_TASK_NOT_FOUND")
        return task


def _parse_1688_offer(value: str) -> tuple[str, str] | None:
    match = _OFFER_PATTERN.fullmatch(value)
    if match is None:
        return None
    supplier_id = match.group(1)
    return supplier_id, f"https://detail.1688.com/offer/{supplier_id}.html"


def _refresh_counts(task: SourceIntakeTask) -> None:
    task.accepted_count = sum(
        item.status in {SourceIntakeItemStatus.ACCEPTED, SourceIntakeItemStatus.REUSED}
        for item in task.items
    )
    task.failed_count = sum(
        item.status in {SourceIntakeItemStatus.FAILED, SourceIntakeItemStatus.DUPLICATE}
        for item in task.items
    )
    waiting = any(item.status == SourceIntakeItemStatus.WAITING_EXECUTOR for item in task.items)
    if waiting:
        task.status = SourceIntakeTaskStatus.WAITING_EXECUTOR
    elif task.failed_count and task.accepted_count:
        task.status = SourceIntakeTaskStatus.PARTIAL_FAILED
    elif task.failed_count:
        task.status = SourceIntakeTaskStatus.FAILED
    else:
        task.status = SourceIntakeTaskStatus.COMPLETED


def _task_view(task: SourceIntakeTask) -> SourceIntakeTaskView:
    return SourceIntakeTaskView(
        id=task.id,
        mode=task.mode,
        status=task.status,
        total_count=task.total_count,
        accepted_count=task.accepted_count,
        failed_count=task.failed_count,
        items=tuple(
            SourceIntakeItemView(
                id=item.id,
                position=item.position,
                submitted_url=item.submitted_url,
                canonical_url=item.canonical_url,
                source_platform=item.source_platform,
                supplier_product_id=item.supplier_product_id,
                status=item.status,
                source_product_id=item.source_product_id,
                snapshot_id=item.snapshot_id,
                failure_code=item.failure_code,
                row_version=item.row_version,
            )
            for item in task.items
        ),
    )


def _digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()

