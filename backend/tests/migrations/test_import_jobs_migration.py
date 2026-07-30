from __future__ import annotations

from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, inspect, text


def test_import_jobs_migration_is_the_registered_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == "0019_operations_sync_foundation"
    revision = script.get_revision("0006_import_jobs")
    assert revision is not None
    assert revision.down_revision == "0005_catalog_correction_order"


def test_import_jobs_offline_ddl_installs_persistence_guards() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    for table_name in ("import_jobs", "import_job_transitions", "import_dispatch_outbox"):
        assert f"CREATE TABLE {table_name}" in ddl
    assert "uq_import_jobs_account_idempotency" in ddl
    assert "uq_import_jobs_account_upload_batch" in ddl
    assert "uq_import_dispatch_outbox_job_generation" in ddl
    assert "uq_import_dispatch_outbox_task_id" in ddl
    assert "claim_token" in ddl
    assert "lease_until" in ddl
    assert "next_attempt_at" in ddl
    assert "attempt_number" in ddl
    assert "request_id" in ddl
    assert "CREATE FUNCTION import_guard_job_mutation()" in ddl
    assert "CREATE FUNCTION import_guard_transition_append_only()" in ddl
    assert "IMPORT_JOB_IMMUTABLE" in ddl
    assert "IMPORT_JOB_TERMINAL" in ddl
    assert "IMPORT_TRANSITION_APPEND_ONLY" in ddl


def test_import_jobs_migration_downgrade_and_reupgrade(alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "0005_catalog_correction_order")
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")


def test_import_jobs_live_schema_keeps_constraints_and_triggers(
    migrated_connection: Connection,
) -> None:
    unique_constraints = {
        item["name"]
        for item in inspect(migrated_connection).get_unique_constraints("import_jobs")
    }
    trigger_names = set(
        migrated_connection.scalars(
            text(
                """SELECT tgname
                FROM pg_trigger
                WHERE tgrelid IN (
                    'import_jobs'::regclass,
                    'import_job_transitions'::regclass
                )
                  AND NOT tgisinternal"""
            )
        )
    )

    assert "uq_import_jobs_account_idempotency" in unique_constraints
    assert "uq_import_jobs_account_upload_batch" in unique_constraints
    assert "trg_import_jobs_mutation_guard" in trigger_names
    assert "trg_import_job_transitions_append_only" in trigger_names
