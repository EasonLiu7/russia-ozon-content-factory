from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.audit.models import AuditEvent
from app.modules.storage.cleanup import (
    CLEANUP_RETRY_BASE_SECONDS,
    MAX_CLEANUP_BATCH_SIZE,
    UploadCleanupService,
)
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.storage.s3 import ObjectNotFound, StorageUnavailable
from app.storage_cleanup_cli import build_parser


class FakeObjectStorage:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self.deleted: list[str] = []
        self.failures: dict[str, list[Exception]] = {}

    def create_presigned_put(self, **_kwargs: object) -> object:
        raise AssertionError("cleanup must not create upload URLs")

    def head(self, **_kwargs: object) -> object:
        raise AssertionError("cleanup must not inspect or list objects")

    def delete_unconfirmed(self, *, object_key: str) -> None:
        # A separate transaction must already observe the phase-one marker.
        with self._session_factory() as session:
            item = session.scalar(select(UploadItem).where(UploadItem.object_key == object_key))
            assert item is not None
            assert item.status is UploadItemStatus.CLEANUP_PENDING
        self.deleted.append(object_key)
        failures = self.failures.get(object_key, [])
        if failures:
            raise failures.pop(0)


@pytest.fixture
def cleanup_context() -> tuple[sessionmaker[Session], FakeObjectStorage, UUID]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    account_id = uuid4()
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized="cleanup@example.test",
                password_hash="test-only-password-hash",
            )
        )
    storage = FakeObjectStorage(factory)
    try:
        yield factory, storage, account_id
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_cleanup_uses_strict_seven_day_boundary_and_excludes_confirmed_and_cleaned(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID],
) -> None:
    factory, storage, account_id = cleanup_context
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    expired = _add_item(factory, account_id, cleanup_after=now - timedelta(microseconds=1))
    exact_boundary = _add_item(factory, account_id, cleanup_after=now)
    confirmed = _add_item(
        factory,
        account_id,
        cleanup_after=now - timedelta(days=1),
        status=UploadItemStatus.CONFIRMED,
    )
    cleaned = _add_item(
        factory,
        account_id,
        cleanup_after=now - timedelta(days=1),
        status=UploadItemStatus.CLEANED,
    )

    result = UploadCleanupService(session_factory=factory, storage=storage).run_once(
        now=now, batch_size=100
    )

    assert result.selected == 1
    assert result.cleaned == 1
    assert storage.deleted == [expired.object_key]
    assert _status(factory, expired.id) is UploadItemStatus.CLEANED
    assert _status(factory, exact_boundary.id) is UploadItemStatus.PENDING
    assert _status(factory, confirmed.id) is UploadItemStatus.CONFIRMED
    assert _status(factory, cleaned.id) is UploadItemStatus.CLEANED


def test_cleanup_passes_each_complete_database_key_and_missing_object_is_idempotent(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID],
) -> None:
    factory, storage, account_id = cleanup_context
    item = _add_item(factory, account_id)
    storage.failures[item.object_key] = [ObjectNotFound("object does not exist")]

    result = UploadCleanupService(session_factory=factory, storage=storage).run_once(batch_size=1)

    assert storage.deleted == [item.object_key]
    assert result.cleaned == 1
    assert result.failed == 0
    assert _status(factory, item.id) is UploadItemStatus.CLEANED


def test_one_storage_failure_does_not_block_other_items_and_leaves_retryable_marker(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID],
) -> None:
    factory, storage, account_id = cleanup_context
    failed = _add_item(factory, account_id, client_id="a-failed")
    succeeded = _add_item(factory, account_id, client_id="b-succeeded")
    storage.failures[failed.object_key] = [
        StorageUnavailable("temporary secret URL https://bad") for _ in range(3)
    ]

    result = UploadCleanupService(
        session_factory=factory, storage=storage, sleeper=lambda _seconds: None
    ).run_once(batch_size=2)

    assert storage.deleted.count(failed.object_key) == 3
    assert storage.deleted.count(succeeded.object_key) == 1
    assert result.cleaned == 1
    assert result.failed == 1
    assert _item_state(factory, failed.id) == (
        UploadItemStatus.CLEANUP_PENDING,
        3,
        "STORAGE_TEMPORARILY_UNAVAILABLE",
    )
    assert _status(factory, succeeded.id) is UploadItemStatus.CLEANED


def test_cleanup_stops_after_three_attempts_and_emits_one_redacted_exhaustion_audit(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID],
) -> None:
    factory, storage, account_id = cleanup_context
    item = _add_item(factory, account_id)
    storage.failures[item.object_key] = [
        StorageUnavailable(
            "https://access:secret@example.test/object?X-Amz-Signature=credential"
        )
        for _ in range(3)
    ]
    service = UploadCleanupService(
        session_factory=factory, storage=storage, sleeper=lambda _seconds: None
    )

    first = service.run_once(batch_size=1)
    second = service.run_once(batch_size=1)

    assert [first.failed, first.exhausted, second.selected] == [1, 1, 0]
    assert storage.deleted == [item.object_key, item.object_key, item.object_key]
    assert _item_state(factory, item.id) == (
        UploadItemStatus.CLEANUP_PENDING,
        3,
        "STORAGE_TEMPORARILY_UNAVAILABLE",
    )
    with factory() as session:
        events = session.scalars(
            select(AuditEvent).where(AuditEvent.action == "storage.upload_item.cleanup_exhausted")
        ).all()
    assert len(events) == 1
    payload = json.dumps(events[0].context, sort_keys=True)
    assert "secret" not in payload.casefold()
    assert "http" not in payload.casefold()
    assert "signature" not in payload.casefold()
    assert events[0].context == {
        "batch_id": str(item.batch_id),
        "cleanup_attempts": 3,
        "failure_code": "STORAGE_TEMPORARILY_UNAVAILABLE",
    }


def test_transient_failure_retries_then_cleans_with_attempt_count(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID],
) -> None:
    factory, storage, account_id = cleanup_context
    item = _add_item(factory, account_id)
    storage.failures[item.object_key] = [StorageUnavailable("temporary")]
    delays: list[float] = []

    result = UploadCleanupService(
        session_factory=factory, storage=storage, sleeper=delays.append
    ).run_once(batch_size=1)

    assert result.cleaned == 1
    assert result.failed == 0
    assert storage.deleted == [item.object_key, item.object_key]
    assert delays == [CLEANUP_RETRY_BASE_SECONDS]
    assert _item_state(factory, item.id) == (UploadItemStatus.CLEANED, 1, None)


def test_success_appends_redacted_audit_without_object_key(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID],
) -> None:
    factory, storage, account_id = cleanup_context
    item = _add_item(factory, account_id)

    UploadCleanupService(session_factory=factory, storage=storage).run_once(batch_size=1)

    with factory() as session:
        event = session.scalar(
            select(AuditEvent).where(AuditEvent.action == "storage.upload_item.cleaned")
        )
    assert event is not None
    assert event.actor_id is None
    assert event.entity_id == str(item.id)
    assert item.object_key not in json.dumps(event.context)
    assert event.context == {
        "batch_id": str(item.batch_id),
        "cleanup_attempts": 0,
        "failure_code": None,
    }


@pytest.mark.parametrize("batch_size", [0, -1, MAX_CLEANUP_BATCH_SIZE + 1])
def test_cleanup_rejects_unbounded_batch_size(
    cleanup_context: tuple[sessionmaker[Session], FakeObjectStorage, UUID], batch_size: int
) -> None:
    factory, storage, _account_id = cleanup_context

    with pytest.raises(ValueError, match="batch_size"):
        UploadCleanupService(session_factory=factory, storage=storage).run_once(
            batch_size=batch_size
        )


def test_cli_help_and_batch_size_bounds(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as help_exit:
        parser.parse_args(["--help"])
    assert help_exit.value.code == 0
    assert "--batch-size" in capsys.readouterr().out
    assert parser.parse_args(["--batch-size", "1"]).batch_size == 1
    assert parser.parse_args(["--batch-size", str(MAX_CLEANUP_BATCH_SIZE)]).batch_size == 100
    with pytest.raises(SystemExit):
        parser.parse_args(["--batch-size", "0"])
    with pytest.raises(SystemExit):
        parser.parse_args(["--batch-size", str(MAX_CLEANUP_BATCH_SIZE + 1)])


def _add_item(
    factory: sessionmaker[Session],
    account_id: UUID,
    *,
    cleanup_after: datetime | None = None,
    status: UploadItemStatus = UploadItemStatus.PENDING,
    client_id: str | None = None,
) -> UploadItem:
    now = datetime.now(UTC)
    resolved_cleanup_after = cleanup_after or now - timedelta(days=8)
    batch = UploadBatch(
        id=uuid4(),
        snapshot_id=uuid4(),
        account_id=account_id,
        source_platform="1688",
        supplier_product_id="123456",
        idempotency_key=f"cleanup-{uuid4()}",
        request_digest="a" * 64,
        status=(
            UploadBatchStatus.CONFIRMED
            if status is UploadItemStatus.CONFIRMED
            else UploadBatchStatus.OPEN
        ),
        item_count=1,
        total_byte_size=3,
        cleanup_after=resolved_cleanup_after,
        confirmed_at=now if status is UploadItemStatus.CONFIRMED else None,
        created_at=min(now - timedelta(days=9), resolved_cleanup_after - timedelta(days=1)),
    )
    item = UploadItem(
        id=uuid4(),
        batch=batch,
        client_id=client_id or f"item-{uuid4()}",
        object_key=f"original/1688/123456/{batch.snapshot_id}/{'a' * 64}.jpg",
        original_filename="test.jpg",
        content_type="image/jpeg",
        byte_size=3,
        sha256_hex="a" * 64,
        checksum_sha256_base64="YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=",
        status=status,
        confirmed_at=now if status is UploadItemStatus.CONFIRMED else None,
    )
    with factory.begin() as session:
        session.add(batch)
        session.add(item)
    return item


def _item_state(
    factory: sessionmaker[Session], item_id: UUID
) -> tuple[UploadItemStatus, int, str | None]:
    with factory() as session:
        item = session.get(UploadItem, item_id)
        assert item is not None
        return item.status, item.cleanup_attempts, item.failure_code


def _status(factory: sessionmaker[Session], item_id: UUID) -> UploadItemStatus:
    return _item_state(factory, item_id)[0]
