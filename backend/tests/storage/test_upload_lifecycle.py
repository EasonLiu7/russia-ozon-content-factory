from __future__ import annotations

import base64
import os
import re
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Event, Lock
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.database import Base, create_engine_from_settings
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
from app.modules.storage.s3 import ObjectNotFound, StorageUnavailable
from app.modules.storage import schemas as storage_schemas
from app.modules.storage import service as storage_service
from app.modules.storage.service import UploadBatchService
from app.modules.storage.types import PresignedUpload, StoredObjectMetadata


_TEST_DATABASE_NAME = re.compile(r"(?:^|[_-])(?:test|verify)(?:$|[_-])", re.IGNORECASE)


class LifecycleStorage:
    def __init__(self) -> None:
        self.presign_calls: list[str] = []
        self.head_calls: list[str] = []
        self.metadata: dict[str, StoredObjectMetadata | Exception] = {}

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
        assert if_none_match == "*"
        self.presign_calls.append(object_key)
        return PresignedUpload(
            url=f"https://storage.test/upload/{len(self.presign_calls)}?signature=opaque",
            required_headers={
                "Content-Type": content_type,
                "Content-Length": str(byte_size),
                "x-amz-checksum-sha256": checksum_sha256_base64,
                "If-None-Match": "*",
            },
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_seconds),
        )

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        self.head_calls.append(object_key)
        result = self.metadata[object_key]
        if isinstance(result, Exception):
            raise result
        return result

    def delete_unconfirmed(self, *, object_key: str) -> None:
        raise NotImplementedError(object_key)


@pytest.fixture()
def db_session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    try:
        with Session(engine, expire_on_commit=False) as session:
            yield session
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _account(session: Session, label: str) -> Account:
    account = Account(
        id=uuid4(),
        email_normalized=f"{label}-{uuid4()}@example.test",
        password_hash="test-only-password-hash",
    )
    session.add(account)
    session.commit()
    return account


def _seed_batch(
    session: Session,
    *,
    account_id: UUID,
    item_statuses: list[UploadItemStatus],
    batch_status: UploadBatchStatus = UploadBatchStatus.OPEN,
) -> UploadBatch:
    batch = UploadBatch(
        id=uuid4(),
        snapshot_id=uuid4(),
        account_id=account_id,
        source_platform="1688",
        supplier_product_id="123456",
        idempotency_key=f"seed-{uuid4()}",
        request_digest="f" * 64,
        status=batch_status,
        item_count=len(item_statuses),
        total_byte_size=len(item_statuses) * 10,
        cleanup_after=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(batch)
    session.flush()
    for index, status in enumerate(item_statuses):
        sha256_hex = f"{index + 1:064x}"
        checksum = base64.b64encode(bytes.fromhex(sha256_hex)).decode("ascii")
        session.add(
            UploadItem(
                id=uuid4(),
                batch_id=batch.id,
                client_id=f"item-{index + 1}",
                object_key=f"original/1688/123456/{batch.snapshot_id}/{sha256_hex}.jpg",
                original_filename=f"image-{index + 1}.jpg",
                content_type="image/jpeg",
                byte_size=10,
                sha256_hex=sha256_hex,
                checksum_sha256_base64=checksum,
                status=status,
                presign_expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
    session.commit()
    return batch


def _service(session: Session, storage: LifecycleStorage) -> UploadBatchService:
    return UploadBatchService(
        session=session,
        repository=UploadBatchRepository(session),
        storage=storage,
        audit_service=AuditService(),
    )


def _valid_metadata(item: UploadItem) -> StoredObjectMetadata:
    return StoredObjectMetadata(
        byte_size=item.byte_size,
        content_type=item.content_type,
        checksum_sha256_base64=item.checksum_sha256_base64,
    )


def test_action_requests_only_accept_unique_client_ids() -> None:
    assert storage_schemas.RefreshUploadBatchRequest(client_ids=["one"]).client_ids == ["one"]
    assert storage_schemas.ConfirmUploadBatchRequest(client_ids=["one", "two"]).client_ids == [
        "one",
        "two",
    ]

    with pytest.raises(ValueError, match="client_id"):
        storage_schemas.RefreshUploadBatchRequest(client_ids=["one", "one"])
    with pytest.raises(ValueError, match="client_id"):
        storage_schemas.ConfirmUploadBatchRequest(client_ids=[])


def test_get_batch_is_owner_scoped_and_missing_is_indistinguishable(
    db_session: Session,
) -> None:
    owner = _account(db_session, "owner")
    other = _account(db_session, "other")
    batch = _seed_batch(
        db_session,
        account_id=owner.id,
        item_statuses=[UploadItemStatus.PENDING],
    )
    service = _service(db_session, LifecycleStorage())

    response = service.get_batch(account_id=owner.id, batch_id=batch.id)

    assert response.batch_id == batch.id
    assert response.status is UploadBatchStatus.OPEN
    assert response.items[0].status is UploadItemStatus.PENDING
    assert response.items[0].upload_url is None
    assert response.items[0].required_headers is None
    assert response.items[0].expires_at is None

    failures: list[Exception] = []
    for account_id, batch_id in ((other.id, batch.id), (owner.id, uuid4())):
        with pytest.raises(storage_service.UploadBatchNotFound) as caught:
            service.get_batch(account_id=account_id, batch_id=batch_id)
        failures.append(caught.value)

    assert {error.code for error in failures} == {"UPLOAD_BATCH_NOT_FOUND"}
    assert len({str(error) for error in failures}) == 1
    assert str(batch.id) not in str(failures[0])


def test_get_batch_masks_database_error_details(db_session: Session) -> None:
    class FailingLookupRepository(UploadBatchRepository):
        def by_id_for_account(
            self,
            *,
            batch_id: UUID,
            account_id: UUID,
            for_update: bool = False,
        ) -> UploadBatch | None:
            del batch_id, account_id, for_update
            raise OperationalError(
                "SELECT internal_private_table",
                {},
                RuntimeError("private database detail"),
            )

    service = UploadBatchService(
        session=db_session,
        repository=FailingLookupRepository(db_session),
        storage=LifecycleStorage(),
        audit_service=AuditService(),
    )

    with pytest.raises(storage_service.UploadLifecycleUnavailable) as caught:
        service.get_batch(account_id=uuid4(), batch_id=uuid4())

    assert caught.value.code == "STORAGE_TEMPORARILY_UNAVAILABLE"
    assert "private" not in str(caught.value).casefold()
    assert "select" not in str(caught.value).casefold()


def test_refresh_only_signs_pending_or_expired_items_and_keeps_terminal_status(
    db_session: Session,
) -> None:
    owner = _account(db_session, "refresh")
    batch = _seed_batch(
        db_session,
        account_id=owner.id,
        item_statuses=[
            UploadItemStatus.PENDING,
            UploadItemStatus.EXPIRED,
            UploadItemStatus.CONFIRMED,
        ],
        batch_status=UploadBatchStatus.EXPIRED,
    )
    storage = LifecycleStorage()
    service = _service(db_session, storage)

    with db_session.begin():
        response = service.refresh(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=["item-1", "item-2", "item-3"],
            request_id="request-refresh",
        )

    by_client_id = {item.client_id: item for item in response.items}
    assert len(storage.presign_calls) == 2
    assert by_client_id["item-1"].upload_url is not None
    assert by_client_id["item-2"].upload_url is not None
    assert by_client_id["item-2"].status is UploadItemStatus.PENDING
    assert by_client_id["item-3"].status is UploadItemStatus.CONFIRMED
    assert by_client_id["item-3"].upload_url is None
    assert response.status is UploadBatchStatus.PARTIALLY_UPLOADED

    events = db_session.scalars(select(AuditEvent).order_by(AuditEvent.created_at)).all()
    assert {
        (event.context["from_status"], event.context["to_status"])
        for event in events
    } == {
        (UploadItemStatus.EXPIRED.value, UploadItemStatus.PENDING.value),
        (UploadBatchStatus.EXPIRED.value, UploadBatchStatus.PARTIALLY_UPLOADED.value),
    }


def test_confirm_heads_each_selected_item_and_derives_monotonic_batch_progress(
    db_session: Session,
) -> None:
    owner = _account(db_session, "confirm")
    batch = _seed_batch(
        db_session,
        account_id=owner.id,
        item_statuses=[UploadItemStatus.PENDING, UploadItemStatus.PENDING],
    )
    items = sorted(batch.items, key=lambda item: item.client_id)
    storage = LifecycleStorage()
    storage.metadata = {item.object_key: _valid_metadata(item) for item in items}
    service = _service(db_session, storage)
    db_session.rollback()

    with db_session.begin():
        first = service.confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=["item-1"],
            request_id="request-confirm-first",
        )
    assert first.status is UploadBatchStatus.PARTIALLY_UPLOADED
    assert first.items[0].status is UploadItemStatus.CONFIRMED

    with db_session.begin():
        second = service.confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=["item-2"],
            request_id="request-confirm-second",
        )
    assert second.status is UploadBatchStatus.CONFIRMED
    assert second.items[0].status is UploadItemStatus.CONFIRMED
    assert storage.head_calls == [items[0].object_key, items[1].object_key]

    batch_events = db_session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "upload_batch")
        .order_by(AuditEvent.created_at)
    ).all()
    assert {
        (event.context["from_status"], event.context["to_status"])
        for event in batch_events
    } == {
        (UploadBatchStatus.OPEN.value, UploadBatchStatus.PARTIALLY_UPLOADED.value),
        (
            UploadBatchStatus.PARTIALLY_UPLOADED.value,
            UploadBatchStatus.READY_TO_CONFIRM.value,
        ),
        (UploadBatchStatus.READY_TO_CONFIRM.value, UploadBatchStatus.CONFIRMED.value),
    }


@pytest.mark.parametrize(
    ("metadata_override", "expected_field"),
    [
        ({"byte_size": 11}, "byte_size"),
        ({"content_type": "image/png"}, "content_type"),
        ({"checksum_sha256_base64": "wrong-checksum"}, "checksum_sha256_base64"),
    ],
)
def test_confirm_mismatch_is_terminal_failed_integrity_and_object_conflict(
    db_session: Session,
    metadata_override: dict[str, object],
    expected_field: str,
) -> None:
    owner = _account(db_session, f"mismatch-{expected_field}")
    batch = _seed_batch(
        db_session,
        account_id=owner.id,
        item_statuses=[UploadItemStatus.PENDING],
    )
    item = batch.items[0]
    values: dict[str, object] = {
        "byte_size": item.byte_size,
        "content_type": item.content_type,
        "checksum_sha256_base64": item.checksum_sha256_base64,
    }
    values.update(metadata_override)
    storage = LifecycleStorage()
    storage.metadata[item.object_key] = StoredObjectMetadata(**values)  # type: ignore[arg-type]
    service = _service(db_session, storage)
    db_session.rollback()

    with db_session.begin():
        response = service.confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=[item.client_id],
            request_id=f"request-mismatch-{expected_field}",
        )

    assert response.status is UploadBatchStatus.BLOCKED
    assert response.items[0].status is UploadItemStatus.FAILED_INTEGRITY
    assert response.items[0].failure_code == "UPLOAD_OBJECT_CONFLICT"
    assert item.status is UploadItemStatus.FAILED_INTEGRITY
    assert item.confirmed_at is None

    audit_count = db_session.scalar(select(func.count()).select_from(AuditEvent))
    db_session.rollback()
    with db_session.begin():
        replay = service.confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=[item.client_id],
            request_id=f"request-mismatch-replay-{expected_field}",
        )
    assert replay.items[0].status is UploadItemStatus.FAILED_INTEGRITY
    assert len(storage.head_calls) == 1
    assert db_session.scalar(select(func.count()).select_from(AuditEvent)) == audit_count


@pytest.mark.parametrize(
    ("storage_error", "result"),
    [
        (ObjectNotFound("synthetic missing object"), "object_not_found"),
        (StorageUnavailable("synthetic storage outage"), "storage_unavailable"),
    ],
)
def test_confirm_recoverable_storage_results_do_not_permanently_fail_item(
    db_session: Session,
    storage_error: Exception,
    result: str,
) -> None:
    owner = _account(db_session, result)
    batch = _seed_batch(
        db_session,
        account_id=owner.id,
        item_statuses=[UploadItemStatus.PENDING],
    )
    item = batch.items[0]
    storage = LifecycleStorage()
    storage.metadata[item.object_key] = storage_error
    db_session.rollback()

    with db_session.begin():
        response = _service(db_session, storage).confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=[item.client_id],
            request_id=f"request-{result}",
        )

    assert response.status is UploadBatchStatus.OPEN
    assert response.items[0].result == result
    assert response.items[0].status is UploadItemStatus.PENDING
    assert item.status is UploadItemStatus.PENDING
    assert item.failure_code is None
    assert db_session.scalar(select(AuditEvent)) is None


def test_confirmed_item_replay_does_not_head_or_duplicate_audit(
    db_session: Session,
) -> None:
    owner = _account(db_session, "replay")
    batch = _seed_batch(
        db_session,
        account_id=owner.id,
        item_statuses=[UploadItemStatus.PENDING],
    )
    item = batch.items[0]
    storage = LifecycleStorage()
    storage.metadata[item.object_key] = _valid_metadata(item)
    service = _service(db_session, storage)
    db_session.rollback()

    with db_session.begin():
        first = service.confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=[item.client_id],
            request_id="request-replay-first",
        )
    event_count = db_session.scalar(select(func.count()).select_from(AuditEvent))
    db_session.rollback()
    with db_session.begin():
        replay = service.confirm(
            account_id=owner.id,
            batch_id=batch.id,
            client_ids=[item.client_id, item.client_id],
            request_id="request-replay-second",
        )

    assert first.model_dump() == replay.model_dump()
    assert storage.head_calls == [item.object_key]
    assert db_session.scalar(select(func.count()).select_from(AuditEvent)) == event_count


def test_item_transition_table_has_exact_approved_terminal_boundaries() -> None:
    assert storage_service.ALLOWED_ITEM_TRANSITIONS == {
        UploadItemStatus.PENDING: {
            UploadItemStatus.UPLOADED,
            UploadItemStatus.EXPIRED,
            UploadItemStatus.CLEANUP_PENDING,
        },
        UploadItemStatus.UPLOADED: {
            UploadItemStatus.CONFIRMED,
            UploadItemStatus.FAILED_INTEGRITY,
        },
        UploadItemStatus.EXPIRED: {
            UploadItemStatus.PENDING,
            UploadItemStatus.CLEANUP_PENDING,
        },
        UploadItemStatus.FAILED_INTEGRITY: set(),
        UploadItemStatus.CLEANUP_PENDING: {UploadItemStatus.CLEANED},
        UploadItemStatus.CONFIRMED: set(),
        UploadItemStatus.CLEANED: set(),
    }


@pytest.fixture()
def postgresql_database_url() -> str:
    database_url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("PostgreSQL row-lock test requires MIGRATION_TEST_DATABASE_URL")
    parsed_url = make_url(database_url)
    database_name = parsed_url.database
    if (
        not parsed_url.drivername.startswith("postgresql")
        or database_name is None
        or _TEST_DATABASE_NAME.search(database_name) is None
    ):
        raise ValueError(
            "MIGRATION_TEST_DATABASE_URL must target a dedicated PostgreSQL test/verify database"
        )
    return database_url


@pytest.fixture()
def postgresql_engine(postgresql_database_url: str) -> Iterator[Engine]:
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


class BlockingHeadStorage(LifecycleStorage):
    def __init__(self, metadata: StoredObjectMetadata) -> None:
        super().__init__()
        self._metadata = metadata
        self._head_started = Event()
        self._release_head = Event()
        self._lock = Lock()

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        with self._lock:
            self.head_calls.append(object_key)
        self._head_started.set()
        if not self._release_head.wait(timeout=20):
            raise TimeoutError("test did not release the first HEAD")
        return self._metadata


def _confirm_in_postgresql_thread(
    engine: Engine,
    *,
    account_id: UUID,
    batch_id: UUID,
    client_id: str,
    request_id: str,
    application_name: str,
    storage: BlockingHeadStorage,
    backend_pids: Queue[int] | None = None,
) -> UploadBatchStatus:
    with Session(engine) as session, session.begin():
        session.execute(
            text("SELECT set_config('application_name', :name, true)"),
            {"name": application_name},
        )
        backend_pid = session.scalar(text("SELECT pg_backend_pid()"))
        assert isinstance(backend_pid, int)
        if backend_pids is not None:
            backend_pids.put_nowait(backend_pid)
        response = UploadBatchService(
            session=session,
            repository=UploadBatchRepository(session),
            storage=storage,
            audit_service=AuditService(),
        ).confirm(
            account_id=account_id,
            batch_id=batch_id,
            client_ids=[client_id],
            request_id=request_id,
        )
    return response.status


def _wait_for_confirm_row_lock(
    engine: Engine,
    *,
    backend_pid: int,
    timeout_seconds: float = 10.0,
) -> None:
    deadline = monotonic() + timeout_seconds
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as controller:
        while True:
            activity: Mapping[str, object] | None = (
                controller.execute(
                    text(
                        """SELECT
                            state,
                            wait_event_type,
                            wait_event,
                            query,
                            EXISTS (
                                SELECT 1 FROM pg_locks
                                WHERE pid = :backend_pid AND NOT granted
                            ) AS has_ungranted_lock
                        FROM pg_stat_activity
                        WHERE pid = :backend_pid"""
                    ),
                    {"backend_pid": backend_pid},
                )
                .mappings()
                .one_or_none()
            )
            if activity is not None:
                query = " ".join(str(activity.get("query", "")).split()).casefold()
                if (
                    activity.get("state") == "active"
                    and activity.get("wait_event_type") == "Lock"
                    and activity.get("has_ungranted_lock") is True
                    and "from upload_batches" in query
                    and "for update" in query
                ):
                    return
            if monotonic() >= deadline:
                raise AssertionError("timed out waiting for upload batch row lock")
            sleep(0.05)


def test_postgresql_concurrent_confirm_uses_one_head_and_one_audit_sequence(
    postgresql_engine: Engine,
) -> None:
    with Session(postgresql_engine, expire_on_commit=False) as session:
        account = _account(session, "postgres-confirm")
        batch = _seed_batch(
            session,
            account_id=account.id,
            item_statuses=[UploadItemStatus.PENDING],
        )
        item = batch.items[0]
        account_id = account.id
        batch_id = batch.id
        client_id = item.client_id
        metadata = _valid_metadata(item)

    storage = BlockingHeadStorage(metadata)
    second_backend_pids: Queue[int] = Queue(maxsize=1)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            _confirm_in_postgresql_thread,
            postgresql_engine,
            account_id=account_id,
            batch_id=batch_id,
            client_id=client_id,
            request_id="request-confirm-racer-one",
            application_name=f"lifecycle-confirm-one-{uuid4().hex}",
            storage=storage,
        )
        assert storage._head_started.wait(timeout=10)
        second = executor.submit(
            _confirm_in_postgresql_thread,
            postgresql_engine,
            account_id=account_id,
            batch_id=batch_id,
            client_id=client_id,
            request_id="request-confirm-racer-two",
            application_name=f"lifecycle-confirm-two-{uuid4().hex}",
            storage=storage,
            backend_pids=second_backend_pids,
        )
        second_pid = second_backend_pids.get(timeout=10)
        try:
            _wait_for_confirm_row_lock(postgresql_engine, backend_pid=second_pid)
            assert not second.done()
        finally:
            storage._release_head.set()
        assert first.result(timeout=20) is UploadBatchStatus.CONFIRMED
        assert second.result(timeout=20) is UploadBatchStatus.CONFIRMED

    with Session(postgresql_engine) as session:
        events = session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_id.in_((str(batch_id), str(item.id))))
            .order_by(AuditEvent.created_at)
        ).all()
    assert storage.head_calls == [item.object_key]
    assert len(events) == 4
    assert {
        (event.context["from_status"], event.context["to_status"])
        for event in events
    } == {
        (UploadItemStatus.PENDING.value, UploadItemStatus.UPLOADED.value),
        (UploadBatchStatus.OPEN.value, UploadBatchStatus.READY_TO_CONFIRM.value),
        (UploadItemStatus.UPLOADED.value, UploadItemStatus.CONFIRMED.value),
        (UploadBatchStatus.READY_TO_CONFIRM.value, UploadBatchStatus.CONFIRMED.value),
    }
