from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError


EXPECTED_TABLES = {"upload_batches", "upload_items"}


def test_upload_storage_migration_revision_is_registered() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == "0005_catalog_correction_event_order"


def test_upload_storage_migration_creates_constraints_and_indexes(
    migrated_connection: Connection,
) -> None:
    inspector = inspect(migrated_connection)

    assert EXPECTED_TABLES <= set(inspector.get_table_names())
    batch_constraints = {
        item["name"]: tuple(item["column_names"])
        for item in inspector.get_unique_constraints("upload_batches")
    }
    item_constraints = {
        item["name"]: tuple(item["column_names"])
        for item in inspector.get_unique_constraints("upload_items")
    }
    assert batch_constraints["uq_upload_batches_snapshot_id"] == ("snapshot_id",)
    assert batch_constraints["uq_upload_batches_account_idempotency"] == (
        "account_id",
        "idempotency_key",
    )
    assert item_constraints["uq_upload_items_object_key"] == ("object_key",)
    assert item_constraints["uq_upload_items_batch_client"] == ("batch_id", "client_id")
    batch_checks = {item["name"] for item in inspector.get_check_constraints("upload_batches")}
    item_checks = {item["name"] for item in inspector.get_check_constraints("upload_items")}
    assert {
        "ck_upload_batches_source_platform",
        "ck_upload_batches_item_count",
        "ck_upload_batches_total_byte_size",
        "ck_upload_batches_status",
        "ck_upload_batches_cleanup_after",
    } <= batch_checks
    assert {
        "ck_upload_items_content_type",
        "ck_upload_items_byte_size",
        "ck_upload_items_sha256_hex",
        "ck_upload_items_status",
        "ck_upload_items_cleanup_attempts",
        "ck_upload_items_cleanup_claim_pair",
    } <= item_checks
    batch_foreign_key = next(iter(inspector.get_foreign_keys("upload_batches")))
    item_foreign_key = next(iter(inspector.get_foreign_keys("upload_items")))
    assert batch_foreign_key["referred_table"] == "accounts"
    assert batch_foreign_key["options"].get("ondelete") == "RESTRICT"
    assert item_foreign_key["referred_table"] == "upload_batches"
    assert item_foreign_key["options"].get("ondelete") == "RESTRICT"
    assert ("account_id", "status", "cleanup_after") in {
        tuple(item["column_names"]) for item in inspector.get_indexes("upload_batches")
    }
    assert ("batch_id", "status") in {
        tuple(item["column_names"]) for item in inspector.get_indexes("upload_items")
    }
    batch_columns = {item["name"]: item for item in inspector.get_columns("upload_batches")}
    item_columns = {item["name"]: item for item in inspector.get_columns("upload_items")}
    assert batch_columns["status"]["type"].length == 18
    assert item_columns["cleanup_attempts"]["default"] == "0"
    assert item_columns["cleanup_claimed_at"]["nullable"]
    assert item_columns["cleanup_claim_token"]["nullable"]
    assert ("status", "cleanup_claimed_at", "cleanup_attempts") in {
        tuple(item["column_names"]) for item in inspector.get_indexes("upload_items")
    }


def test_upload_storage_migration_enforces_uniqueness_and_boundary_checks(
    migrated_connection: Connection,
) -> None:
    account_id = _insert_account(migrated_connection)
    snapshot_id = uuid4()
    batch_id = _insert_batch(
        migrated_connection,
        account_id=account_id,
        snapshot_id=snapshot_id,
        idempotency_key="storage-test-key",
    )
    _insert_item(migrated_connection, batch_id=batch_id)
    migrated_connection.commit()

    with pytest.raises(DBAPIError):
        _insert_batch(migrated_connection, account_id=account_id, snapshot_id=uuid4(), item_count=0)
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(migrated_connection, account_id=account_id, snapshot_id=uuid4(), item_count=201)
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(migrated_connection, account_id=account_id, snapshot_id=uuid4(), total_byte_size=0)
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(
            migrated_connection,
            account_id=account_id,
            snapshot_id=uuid4(),
            total_byte_size=2_147_483_649,
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(
            migrated_connection,
            account_id=account_id,
            snapshot_id=uuid4(),
            cleanup_after=datetime.now(timezone.utc) - timedelta(days=1),
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(
            migrated_connection,
            account_id=account_id,
            snapshot_id=uuid4(),
            source_platform="other",
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(
            migrated_connection,
            account_id=account_id,
            snapshot_id=snapshot_id,
            idempotency_key="different-key",
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(
            migrated_connection,
            account_id=account_id,
            snapshot_id=uuid4(),
            idempotency_key="storage-test-key",
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_batch(
            migrated_connection,
            account_id=account_id,
            snapshot_id=uuid4(),
            status="not-a-status",
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(migrated_connection, batch_id=batch_id, object_key="object/one", client_id="other")
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(migrated_connection, batch_id=batch_id, client_id="one", object_key="object/two")
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(migrated_connection, batch_id=batch_id, client_id="three", byte_size=0)
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(migrated_connection, batch_id=batch_id, client_id="three-high", byte_size=52_428_801)
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(
            migrated_connection, batch_id=batch_id, client_id="four", content_type="image/gif"
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(
            migrated_connection, batch_id=batch_id, client_id="five", sha256_hex="A" * 64
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(
            migrated_connection, batch_id=batch_id, client_id="six", status="not-a-status"
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(migrated_connection, batch_id=batch_id, client_id="seven", cleanup_attempts=-1)
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(
            migrated_connection,
            batch_id=batch_id,
            client_id="claim-time-only",
            cleanup_claimed_at=datetime.now(timezone.utc),
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(
            migrated_connection,
            batch_id=batch_id,
            client_id="claim-token-only",
            cleanup_claim_token=uuid4(),
        )
    migrated_connection.rollback()
    with pytest.raises(DBAPIError):
        _insert_item(migrated_connection, batch_id=batch_id, client_id="eight", original_filename="")
    migrated_connection.rollback()


def test_upload_storage_migration_restricts_deleting_a_batch_with_items(
    migrated_connection: Connection,
) -> None:
    account_id = _insert_account(migrated_connection)
    batch_id = _insert_batch(migrated_connection, account_id=account_id)
    _insert_item(migrated_connection, batch_id=batch_id)
    migrated_connection.commit()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(text("DELETE FROM upload_batches WHERE id=:id"), {"id": batch_id})
    migrated_connection.rollback()
    assert migrated_connection.scalar(text("SELECT count(*) FROM upload_batches WHERE id=:id"), {"id": batch_id}) == 1


def test_upload_storage_migration_round_trips_base_and_head(
    alembic_config: Config, database_url: str
) -> None:
    engine = create_engine(database_url)
    try:
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert EXPECTED_TABLES <= set(inspect(connection).get_table_names())
        command.downgrade(alembic_config, "base")
        with engine.connect() as connection:
            assert EXPECTED_TABLES.isdisjoint(inspect(connection).get_table_names())
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert EXPECTED_TABLES <= set(inspect(connection).get_table_names())
    finally:
        engine.dispose()
        command.downgrade(alembic_config, "base")


def _insert_account(connection: Connection) -> UUID:
    account_id = uuid4()
    connection.execute(
        text(
            """INSERT INTO accounts (id, email_normalized, password_hash, is_active)
            VALUES (:id, :email, 'test-only-password-hash', true)"""
        ),
        {"id": account_id, "email": f"storage-{account_id}@example.test"},
    )
    return account_id


def _insert_batch(
    connection: Connection,
    *,
    account_id: UUID,
    snapshot_id: UUID | None = None,
    source_platform: str = "1688",
    idempotency_key: str | None = None,
    item_count: int = 1,
    total_byte_size: int = 1,
    status: str = "open",
    cleanup_after: datetime | None = None,
) -> UUID:
    batch_id = uuid4()
    connection.execute(
        text(
            """INSERT INTO upload_batches
            (id, snapshot_id, account_id, source_platform, supplier_product_id,
             idempotency_key, request_digest, status, item_count, total_byte_size, cleanup_after)
            VALUES (:id, :snapshot_id, :account_id, :source_platform, '123456',
                    :idempotency_key, :request_digest, :status, :item_count, :total_byte_size,
                    :cleanup_after)"""
        ),
        {
            "id": batch_id,
            "snapshot_id": snapshot_id or uuid4(),
            "account_id": account_id,
            "source_platform": source_platform,
            "idempotency_key": idempotency_key or str(batch_id),
            "request_digest": "a" * 64,
            "status": status,
            "item_count": item_count,
            "total_byte_size": total_byte_size,
            "cleanup_after": cleanup_after or (datetime.now(timezone.utc) + timedelta(days=7)),
        },
    )
    return batch_id


def _insert_item(
    connection: Connection,
    *,
    batch_id: UUID,
    client_id: str = "one",
    object_key: str = "object/one",
    byte_size: int = 1,
    content_type: str = "image/jpeg",
    sha256_hex: str = "a" * 64,
    status: str = "pending",
    cleanup_attempts: int = 0,
    original_filename: str = "image.jpg",
    cleanup_claimed_at: datetime | None = None,
    cleanup_claim_token: UUID | None = None,
) -> None:
    connection.execute(
        text(
            """INSERT INTO upload_items
            (id, batch_id, client_id, object_key, original_filename, content_type,
             byte_size, sha256_hex, checksum_sha256_base64, status, cleanup_attempts,
             cleanup_claimed_at, cleanup_claim_token)
            VALUES (:id, :batch_id, :client_id, :object_key, :original_filename, :content_type,
                    :byte_size, :sha256_hex, :checksum_sha256_base64, :status, :cleanup_attempts,
                    :cleanup_claimed_at, :cleanup_claim_token)"""
        ),
        {
            "id": uuid4(),
            "batch_id": batch_id,
            "client_id": client_id,
            "object_key": object_key,
            "original_filename": original_filename,
            "content_type": content_type,
            "byte_size": byte_size,
            "sha256_hex": sha256_hex,
            "checksum_sha256_base64": "qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqo=",
            "status": status,
            "cleanup_attempts": cleanup_attempts,
            "cleanup_claimed_at": cleanup_claimed_at,
            "cleanup_claim_token": cleanup_claim_token,
        },
    )
