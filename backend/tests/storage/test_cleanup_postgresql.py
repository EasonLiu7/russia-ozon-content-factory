from __future__ import annotations

import os
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.modules.accounts.models import Account
from app.modules.audit.service import AuditService
from app.modules.storage.cleanup import (
    CLEANUP_CLAIM_LEASE_SECONDS,
    CleanupCandidate,
    UploadCleanupService,
)
from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem, UploadItemStatus
from app.modules.storage.repository import UploadBatchRepository
from app.modules.storage.service import UploadBatchService
from app.modules.storage.types import ObjectStorage, PresignedUpload, StoredObjectMetadata

_TEST_DATABASE_NAME = re.compile(r"(?:^|[_-])(?:test|verify)(?:$|[_-])", re.IGNORECASE)


class PostgreSQLStorage:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    def create_presigned_put(self, **_kwargs: object) -> object:
        raise AssertionError

    def head(self, **_kwargs: object) -> object:
        raise AssertionError

    def delete_unconfirmed(self, *, object_key: str) -> None:
        self.deleted.append(object_key)


class BlockingLifecycleStorage(PostgreSQLStorage):
    def __init__(self, *, operation: str) -> None:
        super().__init__()
        self.operation = operation
        self.lifecycle_in_storage = Event()
        self.release_lifecycle = Event()

    def create_presigned_put(self, **_kwargs: object) -> PresignedUpload:
        assert self.operation == "refresh"
        self.lifecycle_in_storage.set()
        assert self.release_lifecycle.wait(timeout=10)
        return PresignedUpload(
            url="https://storage.example.test/upload",
            required_headers={},
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )

    def head(self, **_kwargs: object) -> StoredObjectMetadata:
        assert self.operation == "confirm"
        self.lifecycle_in_storage.set()
        assert self.release_lifecycle.wait(timeout=10)
        return StoredObjectMetadata(
            byte_size=1,
            content_type="image/jpeg",
            checksum_sha256_base64="YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=",
        )


class BlockingClaimService(UploadCleanupService):
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        storage: ObjectStorage,
        claim_locked: Event,
        release_claim: Event,
    ) -> None:
        super().__init__(session_factory=session_factory, storage=storage)
        self._claim_locked = claim_locked
        self._release_claim = release_claim

    def _expire_batch(
        self, batch: UploadBatch, *, session: Session, request_id: str
    ) -> None:
        self._claim_locked.set()
        assert self._release_claim.wait(timeout=10)
        super()._expire_batch(batch, session=session, request_id=request_id)


@pytest.fixture()
def postgresql_engine() -> Iterator[Engine]:
    database_url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("PostgreSQL cleanup tests require MIGRATION_TEST_DATABASE_URL")
    parsed = make_url(database_url)
    if (
        not parsed.drivername.startswith("postgresql")
        or parsed.database is None
        or _TEST_DATABASE_NAME.search(parsed.database) is None
    ):
        raise ValueError("MIGRATION_TEST_DATABASE_URL must target a dedicated test/verify database")
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(config, "head")
    engine = create_engine(database_url, isolation_level="READ COMMITTED")
    try:
        yield engine
    finally:
        engine.dispose()
        command.downgrade(config, "base")


def test_two_postgresql_workers_skip_same_locked_batch_then_clean_both_items(
    postgresql_engine: Engine,
) -> None:
    factory = sessionmaker(bind=postgresql_engine, expire_on_commit=False)
    now = datetime.now(UTC)
    account_id = _account(factory)
    batch_id = uuid4()
    _seed(factory, account_id, now=now, batch_id=batch_id, client_id="one")
    _seed(factory, account_id, now=now, batch_id=batch_id, client_id="two")
    storage = PostgreSQLStorage()
    claim_locked = Event()
    release_claim = Event()
    first = BlockingClaimService(
        session_factory=factory,
        storage=storage,
        claim_locked=claim_locked,
        release_claim=release_claim,
    )
    second = UploadCleanupService(session_factory=factory, storage=storage)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(first.run_once, now=now, batch_size=1)
        try:
            assert claim_locked.wait(timeout=10)
            second_future = executor.submit(second.run_once, now=now, batch_size=1)
            second_result = second_future.result(timeout=10)
        finally:
            release_claim.set()
        first_result = first_future.result(timeout=10)
    third_result = second.run_once(now=now, batch_size=1)

    assert first_result.cleaned == third_result.cleaned == 1
    assert second_result.selected == 0
    assert len(storage.deleted) == 2
    assert len(set(storage.deleted)) == 2


@pytest.mark.parametrize("operation", ["confirm", "refresh"])
def test_postgresql_cleanup_and_lifecycle_share_batch_then_item_lock_order(
    postgresql_engine: Engine,
    operation: str,
) -> None:
    factory = sessionmaker(bind=postgresql_engine, expire_on_commit=False)
    now = datetime.now(UTC)
    account_id = _account(factory)
    batch_id = uuid4()
    _seed(factory, account_id, now=now, batch_id=batch_id, client_id="one")
    storage = BlockingLifecycleStorage(operation=operation)
    cleanup = UploadCleanupService(session_factory=factory, storage=storage)

    with ThreadPoolExecutor(max_workers=2) as executor:
        lifecycle_future = executor.submit(
            _run_lifecycle,
            postgresql_engine,
            storage,
            operation,
            account_id,
            batch_id,
        )
        assert storage.lifecycle_in_storage.wait(timeout=10)
        cleanup_future = executor.submit(cleanup.run_once, now=now, batch_size=1)
        try:
            cleanup_result = cleanup_future.result(timeout=2)
            assert cleanup_result.selected == 0
            assert storage.deleted == []
            assert not lifecycle_future.done()
        finally:
            storage.release_lifecycle.set()
        lifecycle_status = lifecycle_future.result(timeout=10)

    expected_status = (
        UploadItemStatus.CONFIRMED
        if operation == "confirm"
        else UploadItemStatus.PENDING
    )
    assert lifecycle_status is expected_status
    with factory() as session:
        item = session.scalar(
            select(UploadItem).where(UploadItem.batch_id == batch_id)
        )
        assert item is not None and item.status is expected_status


def test_postgresql_stale_claim_recovery_and_token_fencing(
    postgresql_engine: Engine,
) -> None:
    factory = sessionmaker(bind=postgresql_engine, expire_on_commit=False)
    now = datetime.now(UTC)
    account_id = _account(factory)
    old_token = uuid4()
    item_id = _seed(
        factory,
        account_id,
        now=now,
        batch_id=uuid4(),
        status=UploadItemStatus.CLEANUP_PENDING,
        claimed_at=now - timedelta(seconds=CLEANUP_CLAIM_LEASE_SECONDS + 1),
        claim_token=old_token,
    )
    service = UploadCleanupService(session_factory=factory, storage=PostgreSQLStorage())

    candidates = service._reserve_candidates(now=now, limit=1, request_id="pg-reclaim")

    assert len(candidates) == 1
    current = candidates[0]
    stale = CleanupCandidate(item_id, current.batch_id, current.object_key, old_token)
    assert service._record_success(stale, request_id="pg-old") is False
    assert service._record_success(current, request_id="pg-current") is True
    with factory() as session:
        item = session.get(UploadItem, item_id)
        assert item is not None and item.status is UploadItemStatus.CLEANED


def _account(factory: sessionmaker[Session]) -> UUID:
    account_id = uuid4()
    with factory.begin() as session:
        session.add(
            Account(
                id=account_id,
                email_normalized=f"cleanup-pg-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
    return account_id


def _run_lifecycle(
    engine: Engine,
    storage: PostgreSQLStorage,
    operation: str,
    account_id: UUID,
    batch_id: UUID,
) -> UploadItemStatus:
    with Session(engine) as session, session.begin():
        service = UploadBatchService(
            session=session,
            repository=UploadBatchRepository(session),
            storage=storage,
            audit_service=AuditService(),
        )
        if operation == "confirm":
            response = service.confirm(
                account_id=account_id,
                batch_id=batch_id,
                client_ids=["one"],
                request_id="pg-confirm-during-cleanup",
            )
        else:
            response = service.refresh(
                account_id=account_id,
                batch_id=batch_id,
                client_ids=["one"],
                request_id="pg-refresh-during-cleanup",
            )
    return response.items[0].status


def _seed(
    factory: sessionmaker[Session],
    account_id: UUID,
    *,
    now: datetime,
    batch_id: UUID,
    status: UploadItemStatus = UploadItemStatus.PENDING,
    claimed_at: datetime | None = None,
    claim_token: UUID | None = None,
    client_id: str = "one",
) -> UUID:
    item_id = uuid4()
    with factory.begin() as session:
        batch = session.get(UploadBatch, batch_id)
        if batch is None:
            batch = UploadBatch(
                id=batch_id,
                snapshot_id=uuid4(),
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456",
                idempotency_key=f"cleanup-pg-{batch_id}",
                request_digest="a" * 64,
                status=UploadBatchStatus.OPEN,
                item_count=1,
                total_byte_size=1,
                cleanup_after=now - timedelta(days=1),
                created_at=now - timedelta(days=8),
            )
            session.add(batch)
        else:
            batch.item_count += 1
            batch.total_byte_size += 1
        session.add(
            UploadItem(
                id=item_id,
                batch_id=batch_id,
                client_id=client_id,
                object_key=f"original/1688/123456/{batch_id}/{item_id}.jpg",
                original_filename="test.jpg",
                content_type="image/jpeg",
                byte_size=1,
                sha256_hex="a" * 64,
                checksum_sha256_base64="YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=",
                status=status,
                cleanup_claimed_at=claimed_at,
                cleanup_claim_token=claim_token,
            )
        )
    return item_id
