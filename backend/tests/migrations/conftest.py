import os
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text


@pytest.fixture()
def database_url() -> str:
    database_url = os.environ.get("DATABASE_URL")
    if database_url is None:
        pytest.skip("PostgreSQL migration tests require an explicit DATABASE_URL")
    return database_url


@pytest.fixture()
def alembic_config(database_url: str) -> Config:
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture()
def migrated_connection(
    alembic_config: Config, database_url: str
) -> Iterator[Connection]:
    command.upgrade(alembic_config, "head")
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            yield connection
    finally:
        engine.dispose()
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
