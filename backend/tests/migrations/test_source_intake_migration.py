from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0012_source_intake"


def test_source_intake_is_current_head() -> None:
    assert (
        ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        == "0019_operations_sync_foundation"
    )


def test_source_intake_offline_upgrade_and_downgrade() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")

    command.upgrade(config, f"0011_evidence_ledger:{REVISION}", sql=True)
    command.downgrade(config, f"{REVISION}:0011_evidence_ledger", sql=True)
    sql = output.getvalue()

    assert "CREATE TABLE source_intake_tasks" in sql
    assert "CREATE TABLE source_intake_items" in sql
    assert "DROP TABLE source_intake_items" in sql
    assert "DROP TABLE source_intake_tasks" in sql
