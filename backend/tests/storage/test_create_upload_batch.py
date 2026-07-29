from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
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
    PresignedUpload,
)
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


def _item(**overrides: Any) -> dict[str, object]:
    item: dict[str, object] = {
        "client_id": "main-image",
        "filename": "product.jpg",
        "content_type": "image/jpeg",
        "byte_size": 1,
        "sha256": "a" * 64,
    }
    item.update(overrides)
    return item


def test_create_request_accepts_only_strict_supported_declarations() -> None:
    request = CreateUploadBatchRequest(
        supplier_product_id="1234567890",
        items=[UploadItemDeclaration(**_item())],
    )

    assert request.supplier_product_id == "1234567890"
    assert request.items[0].sha256 == "a" * 64

    with pytest.raises(ValidationError):
        UploadItemDeclaration(**_item(checksum_sha256_base64="client-must-not-send-this"))
    with pytest.raises(ValidationError):
        UploadItemDeclaration(**_item(content_type="image/gif"))
    with pytest.raises(ValidationError):
        UploadItemDeclaration(**_item(byte_size=MAX_FILE_BYTES + 1))
    with pytest.raises(ValidationError):
        UploadItemDeclaration(**_item(sha256="A" * 64))


@pytest.mark.parametrize("item_count", [1, 200])
def test_create_request_accepts_batch_file_count_boundaries(item_count: int) -> None:
    items = [
        UploadItemDeclaration(
            **_item(client_id=f"image-{index}", sha256=f"{index:064x}")
        )
        for index in range(item_count)
    ]

    assert len(CreateUploadBatchRequest(supplier_product_id="1", items=items).items) == item_count


@pytest.mark.parametrize("item_count", [0, 201])
def test_create_request_rejects_batch_file_counts_outside_boundaries(item_count: int) -> None:
    items = [
        UploadItemDeclaration(
            **_item(client_id=f"image-{index}", sha256=f"{index:064x}")
        )
        for index in range(item_count)
    ]

    with pytest.raises(ValidationError):
        CreateUploadBatchRequest(supplier_product_id="1", items=items)


def test_create_request_rejects_duplicate_client_ids() -> None:
    with pytest.raises(ValidationError, match="client_id"):
        CreateUploadBatchRequest(
            supplier_product_id="1",
            items=[
                UploadItemDeclaration(**_item(client_id="duplicate", sha256="1" * 64)),
                UploadItemDeclaration(**_item(client_id="duplicate", sha256="2" * 64)),
            ],
        )


def test_create_request_rejects_duplicate_content_with_different_client_ids() -> None:
    with pytest.raises(ValidationError, match="sha256.*content_type"):
        CreateUploadBatchRequest(
            supplier_product_id="1",
            items=[
                UploadItemDeclaration(**_item(client_id="first", sha256="9" * 64)),
                UploadItemDeclaration(**_item(client_id="second", sha256="9" * 64)),
            ],
        )


def test_create_request_allows_same_digest_with_different_content_types() -> None:
    request = CreateUploadBatchRequest(
        supplier_product_id="1",
        items=[
            UploadItemDeclaration(**_item(client_id="jpeg", sha256="9" * 64)),
            UploadItemDeclaration(
                **_item(
                    client_id="png",
                    filename="product.png",
                    content_type="image/png",
                    sha256="9" * 64,
                )
            ),
        ],
    )

    assert [(item.sha256, item.content_type) for item in request.items] == [
        ("9" * 64, "image/jpeg"),
        ("9" * 64, "image/png"),
    ]


@pytest.mark.parametrize(
    "filename",
    [
        "nul\x00image.jpg",
        "c0\x01image.jpg",
        "unit-separator\x1fimage.jpg",
        "delete\x7fimage.jpg",
        "c1\x85image.jpg",
        "path/image.jpg",
        "path\\image.jpg",
    ],
)
def test_upload_item_rejects_control_characters_and_path_separators(
    filename: str,
) -> None:
    with pytest.raises(ValidationError, match="filename"):
        UploadItemDeclaration(**_item(filename=filename))


def test_create_request_enforces_total_batch_byte_limit() -> None:
    exact_limit_items = [
        UploadItemDeclaration(
            **_item(
                client_id=f"image-{index}",
                byte_size=MAX_FILE_BYTES,
                sha256=f"{index + 1:064x}",
            )
        )
        for index in range(40)
    ]
    exact_limit_items.append(
        UploadItemDeclaration(
            **_item(client_id="remainder", byte_size=48 * 1024 * 1024, sha256="f" * 64)
        )
    )

    assert CreateUploadBatchRequest(supplier_product_id="1", items=exact_limit_items)

    over_limit_items = list(exact_limit_items)
    over_limit_items[-1] = UploadItemDeclaration(
        **_item(client_id="remainder", byte_size=48 * 1024 * 1024 + 1, sha256="f" * 64)
    )
    with pytest.raises(ValidationError, match="batch byte"):
        CreateUploadBatchRequest(supplier_product_id="1", items=over_limit_items)


class RecordingStorage:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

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
        self.calls.append(
            {
                "object_key": object_key,
                "content_type": content_type,
                "byte_size": byte_size,
                "checksum_sha256_base64": checksum_sha256_base64,
                "expires_seconds": expires_seconds,
                "if_none_match": if_none_match,
            }
        )
        return PresignedUpload(
            url=f"https://storage.test/{object_key}?signature=opaque",
            required_headers={
                "Content-Type": content_type,
                "x-amz-checksum-sha256": checksum_sha256_base64,
                "If-None-Match": if_none_match,
            },
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )

    def head(self, *, object_key: str) -> object:
        raise NotImplementedError(object_key)

    def delete_unconfirmed(self, *, object_key: str) -> None:
        raise NotImplementedError(object_key)


class FailingPresignStorage(RecordingStorage):
    def __init__(self, *, fail_on_attempt: int) -> None:
        super().__init__()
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
            raise RuntimeError("synthetic presign failure")
        return super().create_presigned_put(
            object_key=object_key,
            content_type=content_type,
            byte_size=byte_size,
            checksum_sha256_base64=checksum_sha256_base64,
            expires_seconds=expires_seconds,
            if_none_match=if_none_match,
        )


class RaceRepository(UploadBatchRepository):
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
            account_id=account_id, idempotency_key=idempotency_key
        )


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


def _account(session: Session, email: str = "upload-owner@example.test") -> Account:
    account = Account(
        id=uuid4(),
        email_normalized=email,
        password_hash="test-only-password-hash",
    )
    session.add(account)
    session.commit()
    return account


def _service(session: Session, storage: RecordingStorage) -> UploadBatchService:
    return UploadBatchService(
        session=session,
        repository=UploadBatchRepository(session),
        storage=storage,
        audit_service=AuditService(),
    )


@pytest.mark.parametrize("presign_seconds", [0, 901])
def test_upload_batch_service_rejects_presign_ttl_outside_safe_range(
    db_session: Session,
    presign_seconds: int,
) -> None:
    with pytest.raises(ValueError, match="presign seconds"):
        UploadBatchService(
            session=db_session,
            repository=UploadBatchRepository(db_session),
            storage=RecordingStorage(),
            audit_service=AuditService(),
            presign_seconds=presign_seconds,
        )


def test_create_batch_derives_checksum_and_server_object_key_in_caller_transaction(
    db_session: Session,
) -> None:
    account = _account(db_session)
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[
            UploadItemDeclaration(
                **_item(filename="client-name.png", sha256="00" * 32)
            )
        ],
    )

    with db_session.begin():
        response = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="create-001",
            request_id="request-001",
            request=request,
        )
        assert db_session.in_transaction()

    expected_checksum = base64.b64encode(bytes.fromhex("00" * 32)).decode("ascii")
    assert response.items[0].checksum_sha256_base64 == expected_checksum
    assert response.items[0].object_key == (
        f"organizations/{INTERNAL_ORGANIZATION_ID}/original/1688/"
        f"123456/{response.snapshot_id}/{'00' * 32}.jpg"
    )
    assert "client-name" not in response.items[0].object_key
    assert storage.calls == [
        {
            "object_key": response.items[0].object_key,
            "content_type": "image/jpeg",
            "byte_size": 1,
            "checksum_sha256_base64": expected_checksum,
            "expires_seconds": 900,
            "if_none_match": "*",
        }
    ]

    batch = db_session.scalar(select(UploadBatch))
    item = db_session.scalar(select(UploadItem))
    audit = db_session.scalar(select(AuditEvent))
    assert batch is not None
    assert item is not None
    assert audit is not None
    assert item.checksum_sha256_base64 == expected_checksum
    assert item.object_key == response.items[0].object_key
    assert item.presign_expires_at is not None
    assert not hasattr(item, "upload_url")
    assert audit.action == "storage.upload_batch.created"
    assert audit.context == {
        "item_count": 1,
        "supplier_product_id": "123456",
        "total_byte_size": 1,
        "status": "open",
    }
    serialized = response.model_dump_json()
    assert "create-001" not in serialized
    assert "test-only-password-hash" not in serialized


def test_account_lock_is_acquired_before_pending_quota_is_read(
    db_session: Session,
) -> None:
    account = _account(db_session, "lock-before-quota@example.test")
    storage = RecordingStorage()
    statements: list[str] = []

    def record_statement(
        _connection: object,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        statements.append(statement)

    bind = db_session.get_bind()
    event.listen(bind, "before_cursor_execute", record_statement)
    try:
        with db_session.begin():
            _service(db_session, storage).create(
                account_id=account.id,
                idempotency_key="lock-before-quota",
                request_id="request-lock-before-quota",
                request=CreateUploadBatchRequest(
                    supplier_product_id="123456",
                    items=[UploadItemDeclaration(**_item(sha256="b" * 64))],
                ),
            )
    finally:
        event.remove(bind, "before_cursor_execute", record_statement)

    account_lock_index = next(
        index
        for index, statement in enumerate(statements)
        if "SELECT accounts.id" in statement
    )
    quota_index = next(
        index
        for index, statement in enumerate(statements)
        if "sum(upload_items.byte_size)" in statement
    )
    assert account_lock_index < quota_index


def test_same_account_key_and_request_returns_original_batch(db_session: Session) -> None:
    account = _account(db_session)
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[UploadItemDeclaration(**_item(sha256="1" * 64))],
    )

    with db_session.begin():
        first = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="same-request",
            request_id="request-first",
            request=request,
        )
    with db_session.begin():
        replay = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="same-request",
            request_id="request-replay",
            request=request,
        )

    assert replay.batch_id == first.batch_id
    assert replay.snapshot_id == first.snapshot_id
    assert len(db_session.scalars(select(UploadBatch)).all()) == 1
    assert len(db_session.scalars(select(AuditEvent)).all()) == 1
    assert len(storage.calls) == 2


def test_idempotent_digest_and_response_normalize_item_order(db_session: Session) -> None:
    account = _account(db_session, "normalized-order@example.test")
    storage = RecordingStorage()
    first_request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[
            UploadItemDeclaration(**_item(client_id="z-item", sha256="7" * 64)),
            UploadItemDeclaration(**_item(client_id="a-item", sha256="8" * 64)),
        ],
    )
    replay_request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=list(reversed(first_request.items)),
    )

    with db_session.begin():
        first = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="normalized-order",
            request_id="request-order-first",
            request=first_request,
        )
    with db_session.begin():
        replay = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="normalized-order",
            request_id="request-order-replay",
            request=replay_request,
        )

    assert replay.batch_id == first.batch_id
    assert [item.client_id for item in first.items] == ["a-item", "z-item"]
    assert [item.client_id for item in replay.items] == ["a-item", "z-item"]


@pytest.mark.parametrize(
    "status",
    [
        UploadBatchStatus.CONFIRMED,
        UploadBatchStatus.BLOCKED,
        UploadBatchStatus.EXPIRED,
    ],
)
def test_terminal_batch_replay_returns_real_status_without_put_urls(
    db_session: Session,
    status: UploadBatchStatus,
) -> None:
    account = _account(db_session, f"replay-{status.value}@example.test")
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[UploadItemDeclaration(**_item(sha256="c" * 64))],
    )
    with db_session.begin():
        created = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="terminal-replay",
            request_id="request-terminal-created",
            request=request,
        )
    batch = db_session.get(UploadBatch, created.batch_id)
    assert batch is not None
    batch.status = status
    batch.items[0].status = (
        UploadItemStatus.CONFIRMED
        if status is UploadBatchStatus.CONFIRMED
        else UploadItemStatus.PENDING
    )
    db_session.commit()
    storage.calls.clear()

    with db_session.begin():
        replay = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="terminal-replay",
            request_id="request-terminal-replay",
            request=request,
        )

    assert replay.batch_id == created.batch_id
    assert replay.status == status.value
    assert storage.calls == []
    assert replay.items[0].upload_url is None
    assert replay.items[0].required_headers is None
    assert replay.items[0].expires_at is None


def test_open_batch_replay_only_signs_pending_items(db_session: Session) -> None:
    account = _account(db_session, "replay-mixed@example.test")
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[
            UploadItemDeclaration(**_item(client_id="confirmed", sha256="d" * 64)),
            UploadItemDeclaration(**_item(client_id="pending", sha256="e" * 64)),
        ],
    )
    with db_session.begin():
        created = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="mixed-replay",
            request_id="request-mixed-created",
            request=request,
        )
    batch = db_session.get(UploadBatch, created.batch_id)
    assert batch is not None
    by_client_id = {item.client_id: item for item in batch.items}
    by_client_id["confirmed"].status = UploadItemStatus.CONFIRMED
    db_session.commit()
    storage.calls.clear()

    with db_session.begin():
        replay = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="mixed-replay",
            request_id="request-mixed-replay",
            request=request,
        )

    replay_by_client_id = {item.client_id: item for item in replay.items}
    assert [call["object_key"] for call in storage.calls] == [
        by_client_id["pending"].object_key
    ]
    assert replay_by_client_id["pending"].upload_url is not None
    assert replay_by_client_id["confirmed"].upload_url is None
    assert replay_by_client_id["confirmed"].required_headers is None
    assert replay_by_client_id["confirmed"].expires_at is None


def test_same_account_key_with_different_request_is_rejected(db_session: Session) -> None:
    account = _account(db_session)
    storage = RecordingStorage()
    original = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[UploadItemDeclaration(**_item(sha256="1" * 64))],
    )
    changed = CreateUploadBatchRequest(
        supplier_product_id="654321",
        items=[UploadItemDeclaration(**_item(sha256="1" * 64))],
    )

    with db_session.begin():
        _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="reused-key",
            request_id="request-original",
            request=original,
        )

    with pytest.raises(IdempotencyKeyReused) as raised:
        with db_session.begin():
            _service(db_session, storage).create(
                account_id=account.id,
                idempotency_key="reused-key",
                request_id="request-changed",
                request=changed,
            )

    assert raised.value.code == "IDEMPOTENCY_KEY_REUSED"
    assert len(db_session.scalars(select(UploadBatch)).all()) == 1


def test_different_accounts_can_reuse_key_and_digest_excludes_key(
    db_session: Session,
) -> None:
    first_account = _account(db_session, "first-upload@example.test")
    second_account = _account(db_session, "second-upload@example.test")
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[UploadItemDeclaration(**_item(sha256="2" * 64))],
    )

    responses = []
    for account_id, idempotency_key in (
        (first_account.id, "shared-key"),
        (second_account.id, "shared-key"),
        (first_account.id, "different-key"),
    ):
        with db_session.begin():
            responses.append(
                _service(db_session, storage).create(
                    account_id=account_id,
                    idempotency_key=idempotency_key,
                    request_id=f"request-{idempotency_key}-{account_id}",
                    request=request,
                )
            )

    assert len({response.batch_id for response in responses}) == 3
    batches = db_session.scalars(select(UploadBatch)).all()
    assert len(batches) == 3
    assert len({batch.request_digest for batch in batches}) == 1


def test_account_quota_counts_only_requested_accounts_unconfirmed_bytes(
    db_session: Session,
) -> None:
    account = _account(db_session, "quota-owner@example.test")
    other_account = _account(db_session, "quota-other@example.test")
    now = datetime.now(UTC)
    pending_batches = [
        UploadBatch(
            id=uuid4(),
            snapshot_id=uuid4(),
            account_id=account.id,
            source_platform="1688",
            supplier_product_id="1",
            idempotency_key=f"pending-existing-{index}",
            request_digest=f"{index + 1:064x}",
            status=UploadBatchStatus.OPEN,
            item_count=1,
            total_byte_size=MAX_BATCH_BYTES if index < 4 else MAX_BATCH_BYTES - 1,
            cleanup_after=now + timedelta(days=7),
        )
        for index in range(5)
    ]
    confirmed_batch = UploadBatch(
        id=uuid4(),
        snapshot_id=uuid4(),
        account_id=account.id,
        source_platform="1688",
        supplier_product_id="1",
        idempotency_key="confirmed-existing",
        request_digest="a" * 64,
        status=UploadBatchStatus.CONFIRMED,
        item_count=1,
        total_byte_size=MAX_BATCH_BYTES,
        cleanup_after=now + timedelta(days=7),
        confirmed_at=now,
    )
    other_batch = UploadBatch(
        id=uuid4(),
        snapshot_id=uuid4(),
        account_id=other_account.id,
        source_platform="1688",
        supplier_product_id="1",
        idempotency_key="other-existing",
        request_digest="b" * 64,
        status=UploadBatchStatus.OPEN,
        item_count=1,
        total_byte_size=MAX_BATCH_BYTES,
        cleanup_after=now + timedelta(days=7),
    )
    for batch in pending_batches:
        _attach_quota_items(batch, status=UploadItemStatus.PENDING)
    _attach_quota_items(confirmed_batch, status=UploadItemStatus.CONFIRMED)
    _attach_quota_items(other_batch, status=UploadItemStatus.PENDING)
    db_session.add_all(
        [
            *pending_batches,
            confirmed_batch,
            other_batch,
        ]
    )
    db_session.commit()
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[UploadItemDeclaration(**_item(byte_size=1, sha256="3" * 64))],
    )

    with db_session.begin():
        _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="quota-exact",
            request_id="request-quota-exact",
            request=request,
        )

    with pytest.raises(UploadPendingQuotaExceeded) as raised:
        with db_session.begin():
            _service(db_session, storage).create(
                account_id=account.id,
                idempotency_key="quota-over",
                request_id="request-quota-over",
                request=request,
            )

    assert raised.value.code == "UPLOAD_PENDING_QUOTA_EXCEEDED"
    assert len(storage.calls) == 1


def _attach_quota_items(batch: UploadBatch, *, status: UploadItemStatus) -> None:
    remaining = batch.total_byte_size
    items: list[UploadItem] = []
    while remaining:
        item_index = len(items)
        byte_size = min(remaining, MAX_FILE_BYTES)
        digest = f"{batch.id.int + item_index:064x}"[-64:]
        items.append(
            UploadItem(
                id=uuid4(),
                client_id=f"quota-{item_index}",
                object_key=f"original/1688/1/{batch.snapshot_id}/{digest}.jpg",
                original_filename="image.jpg",
                content_type="image/jpeg",
                byte_size=byte_size,
                sha256_hex=digest,
                checksum_sha256_base64=(
                    "YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE="
                ),
                status=status,
            )
        )
        remaining -= byte_size
    batch.item_count = len(items)
    batch.items = items


def test_presign_failure_rolls_back_the_entire_caller_transaction(
    db_session: Session,
) -> None:
    account = _account(db_session, "rollback-owner@example.test")
    storage = FailingPresignStorage(fail_on_attempt=2)
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[
            UploadItemDeclaration(**_item(client_id="first", sha256="4" * 64)),
            UploadItemDeclaration(**_item(client_id="second", sha256="5" * 64)),
        ],
    )

    with pytest.raises(RuntimeError, match="synthetic presign failure"):
        with db_session.begin():
            _service(db_session, storage).create(
                account_id=account.id,
                idempotency_key="rollback-key",
                request_id="request-rollback",
                request=request,
            )

    assert storage.attempts == 2
    assert db_session.scalar(select(UploadBatch)) is None
    assert db_session.scalar(select(UploadItem)) is None
    assert db_session.scalar(select(AuditEvent)) is None


def test_unique_constraint_race_reloads_the_winning_idempotent_batch(
    db_session: Session,
) -> None:
    account = _account(db_session, "race-owner@example.test")
    storage = RecordingStorage()
    request = CreateUploadBatchRequest(
        supplier_product_id="123456",
        items=[UploadItemDeclaration(**_item(sha256="6" * 64))],
    )
    with db_session.begin():
        winner = _service(db_session, storage).create(
            account_id=account.id,
            idempotency_key="race-key",
            request_id="request-winner",
            request=request,
        )

    repository = RaceRepository(db_session)
    with db_session.begin():
        replay = UploadBatchService(
            session=db_session,
            repository=repository,
            storage=storage,
            audit_service=AuditService(),
        ).create(
            account_id=account.id,
            idempotency_key="race-key",
            request_id="request-racer",
            request=request,
        )

    assert repository.lookups == 3
    assert replay.batch_id == winner.batch_id
    assert len(db_session.scalars(select(UploadBatch)).all()) == 1
    assert len(db_session.scalars(select(AuditEvent)).all()) == 1
