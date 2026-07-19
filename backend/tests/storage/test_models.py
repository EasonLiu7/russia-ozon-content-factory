from datetime import datetime, timedelta, timezone
from importlib import import_module
from importlib.util import find_spec
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.accounts.models import Account
from app.modules.storage.models import UploadBatch, UploadBatchStatus, UploadItem, UploadItemStatus


def test_storage_models_module_defines_upload_batch_and_item() -> None:
    module_spec = find_spec("app.modules.storage.models")

    assert module_spec is not None


def _repository_class() -> type[object]:
    module_spec = find_spec("app.modules.storage.repository")
    assert module_spec is not None
    return import_module("app.modules.storage.repository").UploadBatchRepository  # type: ignore[no-any-return]


def _constraint_names(table: object) -> set[str]:
    return {
        constraint.name
        for constraint in table.constraints  # type: ignore[union-attr]
        if constraint.name is not None
    }


def test_upload_batch_metadata_encodes_required_uniqueness_checks_and_indexes() -> None:
    table = UploadBatch.__table__

    assert {"uq_upload_batches_snapshot_id", "uq_upload_batches_account_idempotency"} <= _constraint_names(
        table
    )
    assert {
        "ck_upload_batches_source_platform",
        "ck_upload_batches_item_count",
        "ck_upload_batches_total_byte_size",
        "ck_upload_batches_status",
        "ck_upload_batches_cleanup_after",
    } <= _constraint_names(table)
    assert ("account_id", "status", "cleanup_after") in {
        tuple(index.columns.keys()) for index in table.indexes
    }
    assert UploadBatchStatus.CONFIRMED.value in str(table.constraints)


def test_upload_item_metadata_encodes_required_uniqueness_checks_and_restrict_foreign_key() -> None:
    table = UploadItem.__table__

    assert {"uq_upload_items_object_key", "uq_upload_items_batch_client"} <= _constraint_names(table)
    assert {
        "ck_upload_items_content_type",
        "ck_upload_items_byte_size",
        "ck_upload_items_sha256_hex",
        "ck_upload_items_status",
        "ck_upload_items_cleanup_attempts",
    } <= _constraint_names(table)
    assert UploadItemStatus.CLEANUP_PENDING.value in str(table.constraints)
    foreign_key = next(iter(table.c.batch_id.foreign_keys))
    assert foreign_key.ondelete == "RESTRICT"
    assert "delete-orphan" not in UploadBatch.items.property.cascade


def test_upload_batch_account_foreign_key_uses_restrict_delete() -> None:
    foreign_key = next(iter(UploadBatch.__table__.c.account_id.foreign_keys))

    assert foreign_key.ondelete == "RESTRICT"


def test_upload_status_columns_compile_to_lowercase_check_constraints() -> None:
    batch_type = UploadBatch.__table__.c.status.type
    item_type = UploadItem.__table__.c.status.type

    assert batch_type.enums == [status.value for status in UploadBatchStatus]
    assert item_type.enums == [status.value for status in UploadItemStatus]
    assert "VARCHAR" in str(batch_type.compile(dialect=postgresql.dialect()))
    assert "VARCHAR" in str(item_type.compile(dialect=postgresql.dialect()))


def test_orm_columns_keep_database_defaults_aligned_with_the_migration() -> None:
    cleanup_attempts = UploadItem.__table__.c.cleanup_attempts

    assert UploadBatch.__table__.c.status.type.length == 18
    assert cleanup_attempts.server_default is not None
    assert cleanup_attempts.server_default.arg.text == "0"


def test_upload_batch_repository_uses_selectinload_and_locks_requested_batch() -> None:
    repository_class = _repository_class()
    account_id = uuid4()
    batch_id = uuid4()
    session = _RecordingSession(executed_result=UploadBatch())

    loaded = repository_class(session).by_id_for_account(
        batch_id=batch_id, account_id=account_id, for_update=True
    )

    assert loaded is not None
    statement = session.executed_statement
    assert statement is not None
    assert "FOR UPDATE" in _postgresql_sql(statement)
    assert len(statement._with_options) == 1


def test_upload_batch_repository_returns_only_expired_unconfirmed_items_for_cleanup() -> None:
    repository_class = _repository_class()
    now = datetime.now(timezone.utc)
    expected_item = UploadItem(object_key="object/pending")
    session = _RecordingSession(scalars_result=[expected_item])

    items = repository_class(session).expired_items_for_cleanup(now=now, limit=10)

    assert list(items) == [expected_item]
    statement = session.scalars_statement
    assert statement is not None
    sql = _postgresql_sql(statement)
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "cleanup_after" in sql
    assert "confirmed" in sql
    assert "cleanup_pending" in sql
    assert "cleaned" in sql


def test_pending_bytes_counts_all_unconfirmed_statuses_for_only_the_requested_account() -> None:
    repository_class = _repository_class()
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    account_id = uuid4()
    other_account_id = uuid4()
    now = datetime.now(timezone.utc)

    try:
        with Session(engine) as session:
            session.add_all(
                [
                    Account(
                        id=account_id,
                        email_normalized="pending-bytes@example.test",
                        password_hash="test-only-password-hash",
                    ),
                    Account(
                        id=other_account_id,
                        email_normalized="pending-bytes-other@example.test",
                        password_hash="test-only-password-hash",
                    ),
                ]
            )
            session.add_all(
                [
                    _upload_batch(
                        account_id=account_id,
                        status=UploadBatchStatus.OPEN,
                        total_byte_size=10,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    _upload_batch(
                        account_id=account_id,
                        status=UploadBatchStatus.PARTIALLY_UPLOADED,
                        total_byte_size=20,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    _upload_batch(
                        account_id=account_id,
                        status=UploadBatchStatus.READY_TO_CONFIRM,
                        total_byte_size=30,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    _upload_batch(
                        account_id=account_id,
                        status=UploadBatchStatus.BLOCKED,
                        total_byte_size=40,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    _upload_batch(
                        account_id=account_id,
                        status=UploadBatchStatus.EXPIRED,
                        total_byte_size=50,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    _upload_batch(
                        account_id=account_id,
                        status=UploadBatchStatus.CONFIRMED,
                        total_byte_size=60,
                        cleanup_after=now + timedelta(days=7),
                    ),
                    _upload_batch(
                        account_id=other_account_id,
                        status=UploadBatchStatus.OPEN,
                        total_byte_size=70,
                        cleanup_after=now + timedelta(days=7),
                    ),
                ]
            )
            session.commit()

            assert repository_class(session).pending_bytes_for_account(account_id=account_id) == 150
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _postgresql_sql(statement: object) -> str:
    return str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


class _ScalarResult:
    def __init__(self, value: UploadBatch | None) -> None:
        self._value = value

    def scalar_one_or_none(self) -> UploadBatch | None:
        return self._value


class _ScalarsResult:
    def __init__(self, values: list[UploadItem]) -> None:
        self._values = values

    def all(self) -> list[UploadItem]:
        return self._values


class _RecordingSession:
    def __init__(
        self,
        *,
        executed_result: UploadBatch | None = None,
        scalars_result: list[UploadItem] | None = None,
    ) -> None:
        self._executed_result = executed_result
        self._scalars_result = scalars_result or []
        self.executed_statement: object | None = None
        self.scalars_statement: object | None = None

    def execute(self, statement: object) -> _ScalarResult:
        self.executed_statement = statement
        return _ScalarResult(self._executed_result)

    def scalar(self, _statement: object) -> int:
        return 100

    def scalars(self, statement: object) -> _ScalarsResult:
        self.scalars_statement = statement
        return _ScalarsResult(self._scalars_result)


def _upload_batch(
    *, account_id: object, status: UploadBatchStatus, total_byte_size: int, cleanup_after: datetime
) -> UploadBatch:
    return UploadBatch(
        id=uuid4(),
        snapshot_id=uuid4(),
        account_id=account_id,
        source_platform="1688",
        supplier_product_id="123456",
        idempotency_key=str(uuid4()),
        request_digest="a" * 64,
        status=status,
        item_count=1,
        total_byte_size=total_byte_size,
        cleanup_after=cleanup_after,
    )
