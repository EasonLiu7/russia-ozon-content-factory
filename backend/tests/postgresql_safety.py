from __future__ import annotations

import os
import re
from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.engine import make_url


_TEST_DATABASE_TOKEN = re.compile(
    r"(?:^|[_-])(?:test|verify)(?:$|[_-])",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class PostgreSQLTestTarget:
    url: str
    database_name: str
    database_user: str
    identity: str


def require_destructive_postgresql_test_target() -> PostgreSQLTestTarget:
    database_url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if database_url is None:
        raise RuntimeError("MIGRATION_TEST_DATABASE_URL is not configured")
    parsed = make_url(database_url)
    database_name = parsed.database
    database_user = parsed.username
    if (
        not parsed.drivername.startswith("postgresql")
        or database_name is None
        or database_user is None
        or _TEST_DATABASE_TOKEN.search(database_name) is None
    ):
        raise ValueError(
            "MIGRATION_TEST_DATABASE_URL must target PostgreSQL and its database "
            "name must contain a standalone test/verify token"
        )
    if os.environ.get("ALLOW_DESTRUCTIVE_POSTGRES_TESTS") != "1":
        raise ValueError(
            "ALLOW_DESTRUCTIVE_POSTGRES_TESTS must be exactly '1' before migrations"
        )
    identity = os.environ.get("MIGRATION_TEST_DATABASE_IDENTITY")
    if identity is None:
        raise ValueError("MIGRATION_TEST_DATABASE_IDENTITY must be explicitly configured")
    url_identity = f"{database_name}:{database_user}"
    if identity != url_identity:
        raise ValueError("configured database identity does not match the database URL")
    return PostgreSQLTestTarget(
        url=database_url,
        database_name=database_name,
        database_user=database_user,
        identity=identity,
    )


def verify_live_postgresql_test_identity(
    connection: Connection,
    target: PostgreSQLTestTarget,
) -> None:
    row = connection.execute(
        text("SELECT current_database(), current_user")
    ).one()
    live_identity = f"{row[0]}:{row[1]}"
    if live_identity != target.identity:
        raise ValueError("live database identity does not match the isolated test target")
