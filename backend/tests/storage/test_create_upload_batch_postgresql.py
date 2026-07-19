from __future__ import annotations

import base64
import os
import re
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import create_engine_from_settings
from app.modules.accounts.models import Account
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import AuditService
from app.modules.storage.models import (
    UploadBatch,
    UploadBatchStatus,
    UploadItem,
    UploadItemStatus,
)
from app.modules.storage.repository import UploadBatchRepository
from app.modules.storage.schemas import CreateUploadBatchRequest, UploadItemDeclaration
from app.modules.storage.service import (
    IdempotencyKeyReused,
    UploadBatchService,
    UploadPendingQuotaExceeded,
)
from app.modules.storage.types import (
    MAX_BATCH_BYTES,
    MAX_FILE_BYTES,
    MAX_PENDING_ACCOUNT_BYTES,
    PresignedUpload,
)


_TEST_DATABASE_NAME = re.compile(
    r"(?:^|[_-])(?:test|verify)(?:$|[_-])",
    re.IGNORECASE,
)


class PostgreSQLRecordingStorage:
    def __init__(self, *, fail_on_attempt: int | None = None) -> None:
        self.attempts = 0
        self._fail_on_attempt = fail_on_attempt

    def create_presigned_put(
        self,
        *,
        object_key: str,
        content_type: str,
        byte_size: int,
        checksum_sha256_base64: str,
        expires_seconds: int,
        if_none_match: str,
    ) -> PresignedUpload:
        self.attempts += 1
        if self.attempts == self._fail_on_attempt:
            raise RuntimeError("synthetic PostgreSQL presign failure")
        return PresignedUpload(
            url="https://storage.test/upload",
            required_headers={
                "Content-Type": content_type,
                "Content-Length": str(byte_size),
                "x-amz-checksum-sha256": checksum_sha256_base64,
                "If-None-Match": if_none_match,
            },
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_seconds),
        )

    def head(self, *, object_key: str) -> object:
        raise NotImplementedError(object_key)

    def delete_unconfirmed(self, *, object_key: str) -> None:
        raise NotImplementedError(object_key)


class HiddenInitialLookupRepository(UploadBatchRepository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)
        self.lookups = 0

    def by_account_and_idempotency_key(
        self, *, account_id: UUID, idempotency_key: str
    ) -> UploadBatch | None:
        self.lookups += 1
        if self.lookups <= 2:
            return None
        return super().by_account_and_idempotency_key(
            account_id=account_id,
            idempotency_key=idempotency_key,
        )


class ClaimPathUploadBatchService(UploadBatchService):
    """Exercises the ON CONFLICT race path without the normal account lock."""

    def _lock_account(self, account_id: UUID) -> None:
        del account_id


def _poll_for_upload_insert_lock(
    *,
    probe: Callable[[], Mapping[str, object] | None],
    timeout_seconds: float,
    poll_interval_seconds: float,
    monotonic_clock: Callable[[], float] = monotonic,
    sleeper: Callable[[float], None] = sleep,
) -> None:
    deadline = monotonic_clock() + timeout_seconds
    while True:
        activity = probe()
        if activity is not None and _is_upload_insert_transaction_lock(activity):
            return
        if monotonic_clock() >= deadline:
            raise AssertionError(
                "timed out waiting for upload batch INSERT lock"
            )
        sleeper(poll_interval_seconds)


def _is_upload_insert_transaction_lock(
    activity: Mapping[str, object],
) -> bool:
    query = " ".join(str(activity.get("query", "")).split()).casefold()
    return (
        str(activity.get("state", "")).casefold() == "active"
        and str(activity.get("wait_event_type", "")).casefold() == "lock"
        and str(activity.get("wait_event", "")).casefold() == "transactionid"
        and activity.get("waiting_transactionid") is True
        and "insert into upload_batches" in query
        and "on conflict" in query
    )


def _wait_for_postgresql_upload_insert_lock(
    engine: Engine,
    *,
    backend_pid: int,
    timeout_seconds: float = 10.0,
) -> None:
    with engine.connect().execution_options(
        isolation_level="AUTOCOMMIT"
    ) as controller:

        def probe() -> Mapping[str, object] | None:
            return (
                controller.execute(
                    text(
                        """SELECT
                            activity.state,
                            activity.wait_event_type,
                            activity.wait_event,
                            activity.query,
                            EXISTS (
                                SELECT 1
                                FROM pg_locks AS lock
                                WHERE lock.pid = activity.pid
                                  AND lock.locktype = 'transactionid'
                                  AND NOT lock.granted
                            ) AS waiting_transactionid
                        FROM pg_stat_activity AS activity
                        WHERE activity.pid = :backend_pid"""
                    ),
                    {"backend_pid": backend_pid},
                )
                .mappings()
                .one_or_none()
            )

        _poll_for_upload_insert_lock(
            probe=probe,
            timeout_seconds=timeout_seconds,
            poll_interval_seconds=0.05,
        )


def test_lock_wait_polling_fails_closed_on_timeout() -> None:
    clock_values = iter([0.0, 1.0])

    with pytest.raises(
        AssertionError,
        match="timed out waiting for upload batch INSERT lock",
    ):
        _poll_for_upload_insert_lock(
            probe=lambda: None,
            timeout_seconds=0.5,
            poll_interval_seconds=0.01,
            monotonic_clock=lambda: next(clock_values),
            sleeper=lambda _seconds: None,
        )


def test_lock_wait_polling_requires_target_insert_transaction_lock() -> None:
    activities: list[Mapping[str, object]] = [
        {
            "state": "active",
            "wait_event_type": "Lock",
            "wait_event": "transactionid",
            "query": "SELECT 1",
        },
        {
            "state": "active",
            "wait_event_type": "Client",
            "wait_event": "ClientRead",
            "query": "INSERT INTO upload_batches VALUES (...) ON CONFLICT DO NOTHING",
        },
        {
            "state": "active",
            "wait_event_type": "Lock",
            "wait_event": "transactionid",
            "query": "INSERT INTO upload_batches VALUES (...) ON CONFLICT DO NOTHING",
            "waiting_transactionid": False,
        },
        {
            "state": "active",
            "wait_event_type": "Lock",
            "wait_event": "transactionid",
            "query": "INSERT INTO upload_batches VALUES (...) ON CONFLICT DO NOTHING",
            "waiting_transactionid": True,
        },
    ]
    probes = 0

    def probe() -> Mapping[str, object] | None:
        nonlocal probes
        activity = activities[probes]
        probes += 1
        return activity

    _poll_for_upload_insert_lock(
        probe=probe,
        timeout_seconds=1.0,
        poll_interval_seconds=0.01,
        monotonic_clock=lambda: 0.0,
        sleeper=lambda _seconds: None,
    )

    assert probes == 4


def test_concurrent_request_id_fits_audit_column() -> None:
    request_id = _concurrent_request_id("shared-idempotency-key")
    maximum_length = AuditEvent.__table__.c.request_id.type.length

    assert maximum_length is not None
    assert len(request_id) <= maximum_length


@pytest.fixture()
def postgresql_database_url() -> str:
    database_url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip(
            "PostgreSQL concurrency tests require MIGRATION_TEST_DATABASE_URL"
        )
    parsed_url = make_url(database_url)
    database_name = parsed_url.database
    if (
        not parsed_url.drivername.startswith("postgresql")
        or database_name is None
        or _TEST_DATABASE_NAME.search(database_name) is None
    ):
        raise ValueError(
            "MIGRATION_TEST_DATABASE_URL must target a dedicated PostgreSQL "
            "test/verify database"
        )
    return database_url


@pytest.fixture()
def postgresql_engine(postgresql_database_url: str) -> Engine:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", postgresql_database_url)
    command.upgrade(config, "head")
    engine = create_engine_from_settings(
        Settings(_env_file=None, database_url=postgresql_database_url)
    )
    try:
        yield engine
    finally:
        engine.dispose()
        command.downgrade(config, "base")


def test_postgresql_engine_reports_read_committed(
    postgresql_engine: Engine,
) -> None:
    with postgresql_engine.connect() as connection:
        isolation = connection.scalar(text("SHOW transaction_isolation"))

    assert isolation == "read committed"


def test_same_account_concurrent_different_keys_cannot_exceed_pending_quota(
    postgresql_engine: Engine,
) -> None:
    account_id = _create_account(postgresql_engine, "quota-concurrency")
    _seed_pending_bytes(
        postgresql_engine,
        account_id=account_id,
        batch_count=4,
        bytes_per_batch=MAX_BATCH_BYTES,
    )
    request = _maximum_batch_request("123456")
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _create_in_thread,
                postgresql_engine,
                account_id,
                f"quota-race-{index}",
                request,
                barrier,
            )
            for index in range(2)
        ]
        outcomes = [future.result(timeout=20) for future in futures]

    successes = [outcome for outcome in outcomes if isinstance(outcome, UUID)]
    failures = [
        outcome
        for outcome in outcomes
        if isinstance(outcome, UploadPendingQuotaExceeded)
    ]
    assert len(successes) == 1
    assert len(failures) == 1
    with Session(postgresql_engine) as session:
        pending_bytes = UploadBatchRepository(session).pending_bytes_for_account(
            account_id=account_id
        )
    assert pending_bytes == MAX_PENDING_ACCOUNT_BYTES


def test_same_key_same_digest_concurrently_returns_one_batch_id(
    postgresql_engine: Engine,
) -> None:
    account_id = _create_account(postgresql_engine, "same-key-same-digest")
    request = _small_request("123456", "1")
    barrier = Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _create_in_thread,
                postgresql_engine,
                account_id,
                "shared-idempotency-key",
                request,
                barrier,
            )
            for _ in range(2)
        ]
        outcomes = [future.result(timeout=20) for future in futures]

    assert all(isinstance(outcome, UUID) for outcome in outcomes)
    assert len(set(outcomes)) == 1
    with Session(postgresql_engine) as session:
        count = session.scalar(
            select(func.count())
            .select_from(UploadBatch)
            .where(
                UploadBatch.account_id == account_id,
                UploadBatch.idempotency_key == "shared-idempotency-key",
            )
        )
    assert count == 1


def test_same_key_different_digest_concurrently_has_one_conflict(
    postgresql_engine: Engine,
) -> None:
    account_id = _create_account(postgresql_engine, "same-key-different-digest")
    barrier = Barrier(2)
    requests = [
        _small_request("123456", "2"),
        _small_request("654321", "3"),
    ]

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _create_in_thread,
                postgresql_engine,
                account_id,
                "different-digest-key",
                request,
                barrier,
            )
            for request in requests
        ]
        outcomes = [future.result(timeout=20) for future in futures]

    assert len([outcome for outcome in outcomes if isinstance(outcome, UUID)]) == 1
    conflicts = [
        outcome for outcome in outcomes if isinstance(outcome, IdempotencyKeyReused)
    ]
    assert len(conflicts) == 1
    assert conflicts[0].code == "IDEMPOTENCY_KEY_REUSED"


def test_on_conflict_waits_then_loads_the_committed_winner(
    postgresql_engine: Engine,
) -> None:
    account_id = _create_account(postgresql_engine, "on-conflict-winner")
    request = _small_request("123456", "4")
    winner_batch_id = uuid4()
    winner_snapshot_id = uuid4()
    checksum = base64.b64encode(bytes.fromhex("4" * 64)).decode("ascii")

    winner_session = Session(postgresql_engine, expire_on_commit=False)
    winner_transaction = winner_session.begin()
    winner_session.add(
        UploadBatch(
            id=winner_batch_id,
            snapshot_id=winner_snapshot_id,
            account_id=account_id,
            source_platform="1688",
            supplier_product_id=request.supplier_product_id,
            idempotency_key="on-conflict-key",
            request_digest=_request_digest(request),
            status=UploadBatchStatus.OPEN,
            item_count=1,
            total_byte_size=1,
            cleanup_after=datetime.now(UTC) + timedelta(days=7),
        )
    )
    winner_session.add(
        UploadItem(
            id=uuid4(),
            batch_id=winner_batch_id,
            client_id="item-4",
            object_key=(
                f"original/1688/123456/{winner_snapshot_id}/{'4' * 64}.jpg"
            ),
            original_filename="image.jpg",
            content_type="image/jpeg",
            byte_size=1,
            sha256_hex="4" * 64,
            checksum_sha256_base64=checksum,
        )
    )
    winner_session.flush()

    application_name = f"task4-on-conflict-{uuid4().hex}"
    backend_pids: Queue[int] = Queue(maxsize=1)
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(
        _run_claim_path,
        postgresql_engine,
        account_id,
        request,
        application_name,
        backend_pids,
    )
    try:
        backend_pid = backend_pids.get(timeout=10)
        _wait_for_postgresql_upload_insert_lock(
            postgresql_engine,
            backend_pid=backend_pid,
        )
        assert not future.done()
        winner_transaction.commit()
        replay_batch_id = future.result(timeout=20)
    finally:
        if winner_session.in_transaction():
            winner_session.rollback()
        winner_session.close()
        future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
    assert replay_batch_id == winner_batch_id


def test_postgresql_presign_failure_rolls_back_batch_items_and_audit(
    postgresql_engine: Engine,
) -> None:
    account_id = _create_account(postgresql_engine, "presign-rollback")
    storage = PostgreSQLRecordingStorage(fail_on_attempt=2)
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[
            UploadItemDeclaration(
                client_id="first",
                filename="first.jpg",
                content_type="image/jpeg",
                byte_size=1,
                sha256="5" * 64,
            ),
            UploadItemDeclaration(
                client_id="second",
                filename="second.jpg",
                content_type="image/jpeg",
                byte_size=1,
                sha256="6" * 64,
            ),
        ],
    )

    with pytest.raises(RuntimeError, match="synthetic PostgreSQL presign failure"):
        with Session(postgresql_engine) as session, session.begin():
            UploadBatchService(
                session=session,
                repository=UploadBatchRepository(session),
                storage=storage,
                audit_service=AuditService(),
            ).create(
                account_id=account_id,
                idempotency_key="postgresql-rollback",
                request_id="request-postgresql-rollback",
                request=request,
            )

    with Session(postgresql_engine) as session:
        batch_count = session.scalar(
            select(func.count())
            .select_from(UploadBatch)
            .where(UploadBatch.account_id == account_id)
        )
        item_count = session.scalar(
            select(func.count())
            .select_from(UploadItem)
            .join(UploadBatch)
            .where(UploadBatch.account_id == account_id)
        )
        audit_count = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.actor_id == account_id)
        )
    assert (batch_count, item_count, audit_count) == (0, 0, 0)


def _create_account(engine: Engine, label: str) -> UUID:
    account_id = uuid4()
    with Session(engine) as session, session.begin():
        session.add(
            Account(
                id=account_id,
                email_normalized=f"{label}-{account_id}@example.test",
                password_hash="test-only-password-hash",
            )
        )
    return account_id


def _seed_pending_bytes(
    engine: Engine,
    *,
    account_id: UUID,
    batch_count: int,
    bytes_per_batch: int,
) -> None:
    with Session(engine) as session, session.begin():
        for index in range(batch_count):
            batch_id = uuid4()
            remaining = bytes_per_batch
            item_sizes: list[int] = []
            while remaining:
                item_size = min(remaining, MAX_FILE_BYTES)
                item_sizes.append(item_size)
                remaining -= item_size
            batch = UploadBatch(
                id=batch_id,
                snapshot_id=uuid4(),
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="1",
                idempotency_key=f"seed-{index}-{uuid4()}",
                request_digest=f"{index + 1:064x}",
                status=UploadBatchStatus.OPEN,
                item_count=len(item_sizes),
                total_byte_size=bytes_per_batch,
                cleanup_after=datetime.now(UTC) + timedelta(days=7),
            )
            session.add(batch)
            for item_index, item_size in enumerate(item_sizes):
                digest = f"{index * 1000 + item_index + 1:064x}"
                session.add(
                    UploadItem(
                        id=uuid4(),
                        batch_id=batch_id,
                        client_id=f"seed-{item_index}",
                        object_key=f"original/1688/1/{batch.snapshot_id}/{digest}.jpg",
                        original_filename="image.jpg",
                        content_type="image/jpeg",
                        byte_size=item_size,
                        sha256_hex=digest,
                        checksum_sha256_base64=(
                            "YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE="
                        ),
                        status=UploadItemStatus.PENDING,
                    )
                )


def _maximum_batch_request(supplier_product_id: str) -> CreateUploadBatchRequest:
    items = [
        UploadItemDeclaration(
            client_id=f"item-{index:03d}",
            filename=f"image-{index:03d}.jpg",
            content_type="image/jpeg",
            byte_size=MAX_FILE_BYTES,
            sha256=f"{index + 1:064x}",
        )
        for index in range(40)
    ]
    items.append(
        UploadItemDeclaration(
            client_id="item-remainder",
            filename="image-remainder.jpg",
            content_type="image/jpeg",
            byte_size=48 * 1024 * 1024,
            sha256="f" * 64,
        )
    )
    return CreateUploadBatchRequest(
        supplier_product_id=supplier_product_id,
        items=items,
    )


def _small_request(
    supplier_product_id: str,
    digest_character: str,
) -> CreateUploadBatchRequest:
    return CreateUploadBatchRequest(
        supplier_product_id=supplier_product_id,
        items=[
            UploadItemDeclaration(
                client_id=f"item-{digest_character}",
                filename="image.jpg",
                content_type="image/jpeg",
                byte_size=1,
                sha256=digest_character * 64,
            )
        ],
    )


def _create_in_thread(
    engine: Engine,
    account_id: UUID,
    idempotency_key: str,
    request: CreateUploadBatchRequest,
    barrier: Barrier,
) -> UUID | IdempotencyKeyReused | UploadPendingQuotaExceeded:
    try:
        with Session(engine) as session, session.begin():
            barrier.wait(timeout=10)
            response = UploadBatchService(
                session=session,
                repository=UploadBatchRepository(session),
                storage=PostgreSQLRecordingStorage(),
                audit_service=AuditService(),
            ).create(
                account_id=account_id,
                idempotency_key=idempotency_key,
                request_id=_concurrent_request_id(idempotency_key),
                request=request,
            )
        return response.batch_id
    except (IdempotencyKeyReused, UploadPendingQuotaExceeded) as error:
        return error


def _run_claim_path(
    engine: Engine,
    account_id: UUID,
    request: CreateUploadBatchRequest,
    application_name: str,
    backend_pids: Queue[int],
) -> UUID:
    with Session(engine) as session, session.begin():
        session.execute(
            text(
                "SELECT set_config('application_name', :application_name, true)"
            ),
            {"application_name": application_name},
        )
        backend_pid = session.scalar(text("SELECT pg_backend_pid()"))
        assert isinstance(backend_pid, int)
        backend_pids.put_nowait(backend_pid)
        repository = HiddenInitialLookupRepository(session)
        service = ClaimPathUploadBatchService(
            session=session,
            repository=repository,
            storage=PostgreSQLRecordingStorage(),
            audit_service=AuditService(),
        )
        response = service.create(
            account_id=account_id,
            idempotency_key="on-conflict-key",
            request_id="request-on-conflict-racer",
            request=request,
        )
        assert repository.lookups == 3
    return response.batch_id


def _concurrent_request_id(idempotency_key: str) -> str:
    return f"request-{idempotency_key[:16]}-{uuid4().hex}"


def _request_digest(request: CreateUploadBatchRequest) -> str:
    from app.modules.storage.service import canonical_request_digest

    return canonical_request_digest(request)
