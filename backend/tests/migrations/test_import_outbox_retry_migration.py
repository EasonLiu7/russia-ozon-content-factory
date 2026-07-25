from __future__ import annotations

from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, text


REVISION = "0007_import_outbox_retry"


def test_import_outbox_retry_migration_is_the_registered_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == REVISION
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == "0006_import_jobs"


def test_import_outbox_retry_offline_ddl_replaces_the_attempt_constraint() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    assert (
        "DROP CONSTRAINT ck_import_dispatch_outbox_attempt_count"
        in ddl
    )
    assert "CHECK (attempt_count >= 0)" in ddl

    downgrade_output = StringIO()
    downgrade_config = Config("alembic.ini", output_buffer=downgrade_output)
    command.downgrade(downgrade_config, f"{REVISION}:0006_import_jobs", sql=True)
    downgrade_ddl = downgrade_output.getvalue()
    assert "IMPORT_OUTBOX_DOWNGRADE_ATTEMPTS_EXCEED_THREE" in downgrade_ddl
    assert "CHECK (attempt_count >= 0 AND attempt_count <= 3)" in downgrade_ddl


def test_import_outbox_retry_constraint_is_non_negative(
    migrated_connection: Connection,
) -> None:
    definition = migrated_connection.scalar(
        text(
            """SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'ck_import_dispatch_outbox_attempt_count'"""
        )
    )

    assert isinstance(definition, str)
    assert "attempt_count >= 0" in definition
    assert "attempt_count <= 3" not in definition


def test_import_outbox_retry_migration_round_trips(
    alembic_config: Config,
) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "0006_import_jobs")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
