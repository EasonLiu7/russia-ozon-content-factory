import os
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from tests.postgresql_safety import (
    PostgreSQLTestTarget,
    require_destructive_postgresql_test_target,
    verify_live_postgresql_test_identity,
)


@pytest.fixture()
def postgresql_test_target() -> PostgreSQLTestTarget:
    if os.environ.get("MIGRATION_TEST_DATABASE_URL") is None:
        pytest.skip(
            "PostgreSQL migration tests require an explicit MIGRATION_TEST_DATABASE_URL"
        )
    return require_destructive_postgresql_test_target()


@pytest.fixture()
def database_url(postgresql_test_target: PostgreSQLTestTarget) -> str:
    return postgresql_test_target.url


@pytest.fixture()
def alembic_config(database_url: str) -> Config:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture()
def migrated_connection(
    alembic_config: Config,
    database_url: str,
    postgresql_test_target: PostgreSQLTestTarget,
) -> Iterator[Connection]:
    engine = create_engine(database_url)
    setup_complete = False
    try:
        with engine.connect() as connection:
            verify_live_postgresql_test_identity(connection, postgresql_test_target)
        command.upgrade(alembic_config, "head")
        setup_complete = True
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()
        if setup_complete:
            command.downgrade(alembic_config, "base")


@pytest.fixture()
def audit_event_id(migrated_connection: Connection) -> UUID:
    event_id = uuid4()
    migrated_connection.execute(
        text(
            """INSERT INTO audit_events
            (id, actor_id, action, entity_type, entity_id, request_id,
             before_digest, after_digest, metadata, created_at)
            VALUES (:id, NULL, 'test.created', 'test', 'one', :request_id,
                    NULL, NULL, CAST('{}' AS JSONB), CURRENT_TIMESTAMP)"""
        ),
        {"id": event_id, "request_id": str(uuid4())},
    )
    migrated_connection.commit()
    return event_id
