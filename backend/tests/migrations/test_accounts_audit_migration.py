from collections.abc import Iterable
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account, AccountRole, Role
from app.modules.audit.models import AuditEvent
from tests.migrations import conftest as migration_conftest
from tests.postgresql_safety import (
    PostgreSQLTestTarget,
    verify_live_postgresql_test_identity,
)


EXPECTED_TABLES = {"accounts", "account_roles", "auth_sessions", "audit_events"}


class _IdentityResult:
    def __init__(self, database_name: str, database_user: str) -> None:
        self._row = (database_name, database_user)

    def one(self) -> tuple[str, str]:
        return self._row


class _IdentityConnection:
    def __init__(self, database_name: str, database_user: str) -> None:
        self._result = _IdentityResult(database_name, database_user)

    def execute(self, statement: object) -> _IdentityResult:
        return self._result


def _column_sets(items: Iterable[dict[str, object]]) -> set[tuple[str, ...]]:
    return {tuple(item["column_names"]) for item in items}  # type: ignore[arg-type]


def test_current_migration_revision_is_registered() -> None:
    config = Config("alembic.ini")
    script = ScriptDirectory.from_config(config)

    assert script.get_current_head() == "0005_catalog_correction_event_order"


def test_role_enum_persists_lowercase_business_values() -> None:
    assert AccountRole.__table__.c.role.type.enums == [
        "operator",
        "reviewer",
        "publisher",
    ]


def test_audit_context_uses_jsonb_for_postgresql_and_json_for_sqlite() -> None:
    column_type = AuditEvent.__table__.c.metadata.type

    assert str(column_type.compile(dialect=postgresql.dialect())) == "JSONB"
    assert str(column_type.compile(dialect=sqlite.dialect())) == "JSON"


def test_migration_database_url_uses_dedicated_environment_variable(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    dedicated_url = "postgresql+psycopg://user:password@db/ozon_task3_verify"
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://user:password@db/ozon_content_factory",
    )
    monkeypatch.setenv("MIGRATION_TEST_DATABASE_URL", dedicated_url)
    monkeypatch.setenv("ALLOW_DESTRUCTIVE_POSTGRES_TESTS", "1")
    monkeypatch.setenv(
        "MIGRATION_TEST_DATABASE_IDENTITY", "ozon_task3_verify:user"
    )

    assert request.getfixturevalue("database_url") == dedicated_url


def test_migration_database_url_rejects_production_style_database_name(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    unsafe_url = "postgresql+psycopg://user:password@db/ozon_content_factory"
    monkeypatch.setenv("DATABASE_URL", unsafe_url)
    monkeypatch.setenv("MIGRATION_TEST_DATABASE_URL", unsafe_url)

    with pytest.raises(ValueError, match="standalone test/verify token"):
        request.getfixturevalue("database_url")


def test_live_database_identity_must_match_the_explicit_isolation_identity() -> None:
    target = PostgreSQLTestTarget(
        url="postgresql+psycopg://catalog_user:password@db/ozon_catalog_verify",
        database_name="ozon_catalog_verify",
        database_user="catalog_user",
        identity="ozon_catalog_verify:catalog_user",
    )

    with pytest.raises(ValueError, match="live database identity"):
        verify_live_postgresql_test_identity(
            _IdentityConnection("ozon_catalog_verify", "shared_user"),  # type: ignore[arg-type]
            target,
        )


def test_migration_fixture_never_downgrades_after_live_identity_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = PostgreSQLTestTarget(
        url="postgresql+psycopg://catalog_user:password@db/ozon_catalog_verify",
        database_name="ozon_catalog_verify",
        database_user="catalog_user",
        identity="ozon_catalog_verify:catalog_user",
    )
    downgrade_calls: list[str] = []

    class ConnectionContext:
        def __enter__(self) -> object:
            return object()

        def __exit__(self, *args: object) -> None:
            return None

    class Engine:
        disposed = False

        def connect(self) -> ConnectionContext:
            return ConnectionContext()

        def dispose(self) -> None:
            self.disposed = True

    engine = Engine()
    monkeypatch.setattr(migration_conftest, "create_engine", lambda url: engine)
    monkeypatch.setattr(
        migration_conftest,
        "verify_live_postgresql_test_identity",
        lambda *args: (_ for _ in ()).throw(ValueError("live identity mismatch")),
    )
    monkeypatch.setattr(
        command,
        "downgrade",
        lambda config, revision: downgrade_calls.append(revision),
    )
    fixture = migration_conftest.migrated_connection.__wrapped__(
        Config("alembic.ini"),
        target.url,
        target,
    )

    with pytest.raises(ValueError, match="live identity"):
        next(fixture)

    assert downgrade_calls == []
    assert engine.disposed is True


def test_migration_creates_auth_and_audit_tables(
    migrated_connection: Connection,
) -> None:
    names = set(inspect(migrated_connection).get_table_names())
    assert EXPECTED_TABLES <= names


def test_migration_creates_keys_checks_and_indexes(
    migrated_connection: Connection,
) -> None:
    inspector = inspect(migrated_connection)

    role_pk = inspector.get_pk_constraint("account_roles")
    assert set(role_pk["constrained_columns"]) == {"account_id", "role"}
    role_checks = inspector.get_check_constraints("account_roles")
    assert any(
        "operator" in str(item["sqltext"])
        and "reviewer" in str(item["sqltext"])
        and "publisher" in str(item["sqltext"])
        for item in role_checks
    )

    role_fks = inspector.get_foreign_keys("account_roles")
    assert any(
        item["referred_table"] == "accounts"
        and item["constrained_columns"] == ["account_id"]
        and item["options"].get("ondelete") == "CASCADE"
        for item in role_fks
    )
    session_fks = inspector.get_foreign_keys("auth_sessions")
    assert any(
        item["referred_table"] == "accounts"
        and item["constrained_columns"] == ["account_id"]
        for item in session_fks
    )
    audit_fks = inspector.get_foreign_keys("audit_events")
    assert any(
        item["referred_table"] == "accounts"
        and item["constrained_columns"] == ["actor_id"]
        for item in audit_fks
    )

    account_indexes = inspector.get_indexes("accounts")
    assert any(
        item["unique"] and item["column_names"] == ["email_normalized"]
        for item in account_indexes
    )
    session_indexes = inspector.get_indexes("auth_sessions")
    assert any(
        item["unique"] and item["column_names"] == ["token_digest"]
        for item in session_indexes
    )
    assert ("expires_at",) in _column_sets(session_indexes)

    audit_indexes = _column_sets(inspector.get_indexes("audit_events"))
    assert {("request_id",), ("actor_id",), ("entity_type", "entity_id")} <= audit_indexes


def test_role_round_trip_uses_lowercase_database_value(
    migrated_connection: Connection,
) -> None:
    with Session(bind=migrated_connection, expire_on_commit=False) as session:
        account = Account(
            email_normalized="role-roundtrip@example.test",
            password_hash="test-only-password-hash",
            roles=[AccountRole(role=Role.OPERATOR)],
        )
        session.add(account)
        session.commit()

        stored_role = migrated_connection.scalar(
            text("SELECT role FROM account_roles WHERE account_id=:account_id"),
            {"account_id": account.id},
        )
        session.expire_all()
        loaded_role = session.get(AccountRole, (account.id, Role.OPERATOR))

        assert stored_role == "operator"
        assert loaded_role is not None
        assert loaded_role.role is Role.OPERATOR


def test_audit_context_maps_to_metadata_jsonb(
    migrated_connection: Connection,
) -> None:
    columns = {item["name"]: item for item in inspect(migrated_connection).get_columns("audit_events")}

    assert "metadata" in columns
    assert "context" not in columns
    assert str(columns["metadata"]["type"]) == "JSONB"


def _assert_audit_event_still_exists(connection: Connection, event_id: UUID) -> None:
    assert connection.scalar(
        text("SELECT count(*) FROM audit_events WHERE id=:id"), {"id": event_id}
    ) == 1


def test_database_rejects_audit_update(
    migrated_connection: Connection, audit_event_id: UUID
) -> None:
    with pytest.raises(DBAPIError, match="audit events are append-only"):
        migrated_connection.execute(
            text("UPDATE audit_events SET action='tampered' WHERE id=:id"),
            {"id": audit_event_id},
        )
    migrated_connection.rollback()
    _assert_audit_event_still_exists(migrated_connection, audit_event_id)


def test_database_rejects_audit_delete(
    migrated_connection: Connection, audit_event_id: UUID
) -> None:
    with pytest.raises(DBAPIError, match="audit events are append-only"):
        migrated_connection.execute(
            text("DELETE FROM audit_events WHERE id=:id"),
            {"id": audit_event_id},
        )
    migrated_connection.rollback()
    _assert_audit_event_still_exists(migrated_connection, audit_event_id)


def test_downgrade_removes_tables_trigger_and_function(
    alembic_config: Config, database_url: str
) -> None:
    engine = create_engine(database_url)
    try:
        command.upgrade(alembic_config, "head")
        command.downgrade(alembic_config, "base")
        with engine.connect() as connection:
            assert EXPECTED_TABLES.isdisjoint(inspect(connection).get_table_names())
            assert connection.scalar(
                text("SELECT to_regprocedure('reject_audit_mutation()')")
            ) is None
            assert connection.scalar(
                text(
                    """SELECT count(*) FROM pg_trigger
                    WHERE tgname = 'audit_events_append_only'"""
                )
            ) == 0
    finally:
        engine.dispose()
        command.downgrade(alembic_config, "base")
