from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.modules.catalog.models import CaptureSnapshot
from app.modules.catalog.types import SnapshotStatus
from app.modules.sourcing.service import SourceIntakeError, SourceIntakeService
from tests.production.fixtures import make_account


ACCOUNT_ID = UUID(int=1)
OTHER_ACCOUNT_ID = UUID(int=2)
SNAPSHOT_ID = UUID(int=30)


def test_multi_link_intake_is_idempotent_and_classifies_each_item(session: Session) -> None:
    service = _service(session)
    urls = (
        "https://detail.1688.com/offer/123456.html?spm=runtime",
        "https://detail.1688.com/offer/123456.html",
        "https://detail.1688.com/offer/987654.html",
        "https://example.com/not-allowed",
    )

    first = service.create_link_task(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="links-1",
        request_id="request-1",
        source_urls=urls,
    )
    replay = service.create_link_task(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="links-1",
        request_id="request-2",
        source_urls=urls,
    )

    assert replay.id == first.id
    assert first.total_count == 4
    assert [item.status.value for item in first.items] == [
        "WAITING_EXECUTOR",
        "DUPLICATE",
        "WAITING_EXECUTOR",
        "FAILED",
    ]
    assert first.items[0].canonical_url == "https://detail.1688.com/offer/123456.html"
    assert first.items[3].failure_code == "SOURCE_URL_UNSUPPORTED"


def test_adapter_accepts_only_confirmed_snapshot_for_same_source(session: Session) -> None:
    service = _service(session)
    task = service.create_link_task(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="links-2",
        request_id="request-1",
        source_urls=("https://detail.1688.com/offer/123456.html",),
    )
    source_id = task.items[0].source_product_id
    assert source_id is not None
    session.add(
        CaptureSnapshot(
            id=SNAPSHOT_ID,
            account_id=ACCOUNT_ID,
            source_product_id=source_id,
            schema_version="1.1",
            semantic_digest="a" * 64,
            manifest_json={"source": {"supplier_product_id": "123456"}},
            status=SnapshotStatus.CONFIRMED,
            first_captured_at=datetime.now(UTC),
            confirmed_at=datetime.now(UTC),
        )
    )
    session.commit()

    completed = service.attach_snapshot(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        task_id=task.id,
        item_id=task.items[0].id,
        snapshot_id=SNAPSHOT_ID,
        expected_version=1,
        request_id="adapter-1",
    )

    assert completed.status.value == "COMPLETED"
    assert completed.accepted_count == 1
    assert completed.items[0].snapshot_id == SNAPSHOT_ID


def test_cross_account_task_is_hidden(session: Session) -> None:
    service = _service(session)
    task = service.create_link_task(
        account_id=ACCOUNT_ID,
        actor_id=ACCOUNT_ID,
        idempotency_key="links-3",
        request_id="request-1",
        source_urls=("https://detail.1688.com/offer/123456.html",),
    )

    with pytest.raises(SourceIntakeError) as hidden:
        service.get_task(account_id=OTHER_ACCOUNT_ID, task_id=task.id)

    assert hidden.value.code == "SOURCE_TASK_NOT_FOUND"


def _service(session: Session) -> SourceIntakeService:
    session.add_all(
        [
            make_account(account_id=ACCOUNT_ID, email="owner@example.test"),
            make_account(account_id=OTHER_ACCOUNT_ID, email="other@example.test"),
        ]
    )
    session.commit()
    return SourceIntakeService(
        sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    )

