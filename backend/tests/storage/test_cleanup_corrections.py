from __future__ import annotations

from datetime import UTC, datetime, timedelta
from threading import active_count
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.storage.cleanup import CLEANUP_CLAIM_LEASE_SECONDS, UploadCleanupService
from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem, UploadItemStatus
from app.modules.storage.repository import UploadBatchRepository


class RecordingStorage:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    def create_presigned_put(self, **_kwargs: object) -> object:
        raise AssertionError

    def head(self, **_kwargs: object) -> object:
        raise AssertionError

    def delete_unconfirmed(self, *, object_key: str) -> None:
        self.deleted.append(object_key)


class FailingStorage(RecordingStorage):
    def delete_unconfirmed(self, *, object_key: str) -> None:
        self.deleted.append(object_key)
        raise RuntimeError("synthetic storage timeout")


class FailFirstCleanAudit(AuditService):
    def __init__(self) -> None:
        self.failed = False

    def append(self, session: Session, draft: AuditEventDraft) -> AuditEvent:
        if draft.action == "storage.upload_item.cleaned" and not self.failed:
            self.failed = True
            raise RuntimeError("synthetic secret commit failure https://internal")
        return super().append(session, draft)


def test_stale_lease_is_reclaimed_and_old_token_cannot_write_result() -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    old_token = uuid4()
    item_id = _seed(
        factory,
        account_id,
        now=now,
        item_status=UploadItemStatus.CLEANUP_PENDING,
        claimed_at=now - timedelta(seconds=CLEANUP_CLAIM_LEASE_SECONDS + 1),
        claim_token=old_token,
    )
    service = UploadCleanupService(session_factory=factory, storage=RecordingStorage())

    candidates = service._reserve_candidates(now=now, limit=1, request_id="lease-reclaim")

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.claim_token != old_token
    stale = candidate.__class__(
        item_id=candidate.item_id,
        batch_id=candidate.batch_id,
        object_key=candidate.object_key,
        claim_token=old_token,
    )
    assert service._record_success(stale, request_id="old-worker") is False
    with factory() as session:
        item = session.get(UploadItem, item_id)
        assert item is not None
        assert item.status is UploadItemStatus.CLEANUP_PENDING
        assert item.cleanup_claim_token == candidate.claim_token


def test_claim_expires_open_batch_once_and_leaves_blocked_batch_blocked() -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    open_batch = uuid4()
    blocked_batch = uuid4()
    _seed(factory, account_id, now=now, batch_id=open_batch, client_id="one")
    _seed(factory, account_id, now=now, batch_id=open_batch, client_id="two")
    _seed(
        factory,
        account_id,
        now=now,
        batch_id=blocked_batch,
        batch_status=UploadBatchStatus.BLOCKED,
    )
    service = UploadCleanupService(session_factory=factory, storage=RecordingStorage())

    candidates = service._reserve_candidates(now=now, limit=3, request_id="batch-expire")

    assert len(candidates) == 3
    with factory() as session:
        open_record = session.get(UploadBatch, open_batch)
        blocked_record = session.get(UploadBatch, blocked_batch)
        assert open_record is not None and open_record.status is UploadBatchStatus.EXPIRED
        assert blocked_record is not None and blocked_record.status is UploadBatchStatus.BLOCKED
        events = session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "storage.upload_batch.status_changed",
                AuditEvent.entity_id == str(open_batch),
            )
        ).all()
    assert len(events) == 1
    assert events[0].context == {"from_status": "open", "to_status": "expired"}


def test_claim_batch_limit_is_shared_fairly_across_oldest_candidate_batches() -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    first_batch = uuid4()
    second_batch = uuid4()
    for index in range(3):
        _seed(
            factory,
            account_id,
            now=now,
            batch_id=first_batch,
            client_id=f"first-{index}",
        )
        _seed(
            factory,
            account_id,
            now=now,
            batch_id=second_batch,
            client_id=f"second-{index}",
        )

    candidates = UploadCleanupService(
        session_factory=factory, storage=RecordingStorage()
    )._reserve_candidates(now=now, limit=2, request_id="fair-claim")

    assert len(candidates) == 2
    assert {candidate.batch_id for candidate in candidates} == {
        first_batch,
        second_batch,
    }


def test_pending_quota_releases_each_item_only_after_it_is_cleaned() -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    batch_id = uuid4()
    _seed(factory, account_id, now=now, batch_id=batch_id, client_id="one", byte_size=5)
    _seed(factory, account_id, now=now, batch_id=batch_id, client_id="two", byte_size=5)
    service = UploadCleanupService(session_factory=factory, storage=RecordingStorage())

    with factory() as session:
        assert UploadBatchRepository(session).pending_bytes_for_account(account_id=account_id) == 10
    first = service.run_once(now=now, batch_size=1)
    with factory() as session:
        after_first = UploadBatchRepository(session).pending_bytes_for_account(
            account_id=account_id
        )
    second = service.run_once(now=now, batch_size=1)
    with factory() as session:
        after_second = UploadBatchRepository(session).pending_bytes_for_account(
            account_id=account_id
        )

    assert first.cleaned == 1 and after_first == 5
    assert second.cleaned == 1 and after_second == 0


def test_repeated_storage_timeouts_do_not_accumulate_cleanup_threads() -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    item_id = _seed(factory, account_id, now=now)
    before_threads = active_count()
    service = UploadCleanupService(
        session_factory=factory,
        storage=FailingStorage(),
        sleeper=lambda _seconds: None,
    )

    result = service.run_once(now=now, batch_size=1)

    assert active_count() == before_threads
    assert result.exhausted == 1
    with factory() as session:
        item = session.get(UploadItem, item_id)
        assert item is not None
        assert item.cleanup_attempts == 3
        assert item.status is UploadItemStatus.CLEANUP_PENDING
        assert item.cleanup_claim_token is None


def test_first_result_transaction_failure_does_not_block_next_exact_key() -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    first_id = _seed(factory, account_id, now=now, batch_id=uuid4())
    second_id = _seed(factory, account_id, now=now, batch_id=uuid4())
    storage = RecordingStorage()

    result = UploadCleanupService(
        session_factory=factory,
        storage=storage,
        audit_service=FailFirstCleanAudit(),
    ).run_once(now=now, batch_size=2)

    assert len(storage.deleted) == 2
    assert len(set(storage.deleted)) == 2
    assert result.cleaned == 1
    assert result.failed == 1
    assert result.result_write_failed == 1
    assert "secret" not in repr(result).casefold()
    assert "http" not in repr(result).casefold()
    with factory() as session:
        states: dict[UUID, UploadItemStatus] = {}
        for item_id in (first_id, second_id):
            item = session.get(UploadItem, item_id)
            assert item is not None
            states[item_id] = item.status
    assert set(states.values()) == {
        UploadItemStatus.CLEANUP_PENDING,
        UploadItemStatus.CLEANED,
    }


@pytest.mark.parametrize(
    "status",
    [UploadItemStatus.UPLOADED, UploadItemStatus.FAILED_INTEGRITY],
)
def test_all_approved_unconfirmed_states_use_cleanup_transition(
    status: UploadItemStatus,
) -> None:
    factory, account_id = _database()
    now = datetime(2026, 7, 20, 12, tzinfo=UTC)
    item_id = _seed(factory, account_id, now=now, item_status=status)

    result = UploadCleanupService(
        session_factory=factory, storage=RecordingStorage()
    ).run_once(now=now, batch_size=1)

    assert result.cleaned == 1
    with factory() as session:
        item = session.get(UploadItem, item_id)
        assert item is not None and item.status is UploadItemStatus.CLEANED


def _database() -> tuple[sessionmaker[Session], UUID]:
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
                email_normalized=f"cleanup-correction-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
    return factory, account_id


def _seed(
    factory: sessionmaker[Session],
    account_id: UUID,
    *,
    now: datetime,
    batch_id: UUID | None = None,
    client_id: str = "one",
    batch_status: UploadBatchStatus = UploadBatchStatus.OPEN,
    item_status: UploadItemStatus = UploadItemStatus.PENDING,
    claimed_at: datetime | None = None,
    claim_token: UUID | None = None,
    byte_size: int = 1,
) -> UUID:
    resolved_batch_id = batch_id or uuid4()
    item_id = uuid4()
    with factory.begin() as session:
        batch = session.get(UploadBatch, resolved_batch_id)
        if batch is None:
            batch = UploadBatch(
                id=resolved_batch_id,
                snapshot_id=uuid4(),
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key=f"cleanup-{resolved_batch_id}",
                request_digest="a" * 64,
                status=batch_status,
                item_count=1,
                total_byte_size=byte_size,
                cleanup_after=now - timedelta(days=1),
                created_at=now - timedelta(days=8),
            )
            session.add(batch)
        else:
            batch.item_count += 1
            batch.total_byte_size += byte_size
        session.add(
            UploadItem(
                id=item_id,
                batch_id=resolved_batch_id,
                client_id=client_id,
                object_key=f"original/1688/123456/{resolved_batch_id}/{item_id}.jpg",
                original_filename="test.jpg",
                content_type="image/jpeg",
                byte_size=byte_size,
                sha256_hex="a" * 64,
                checksum_sha256_base64="YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=",
                status=item_status,
                cleanup_claimed_at=claimed_at,
                cleanup_claim_token=claim_token,
            )
        )
    return item_id
