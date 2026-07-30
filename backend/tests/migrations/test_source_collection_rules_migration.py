from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0013_source_collection_rules"
CURRENT_HEAD = "0019_operations_sync_foundation"


def test_source_collection_rules_is_current_head() -> None:
    assert ScriptDirectory.from_config(Config("alembic.ini")).get_current_head() == CURRENT_HEAD


def test_source_collection_rules_offline_upgrade_and_downgrade() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0012_source_intake:{REVISION}", sql=True)
    command.downgrade(config, f"{REVISION}:0012_source_intake", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE source_collection_rules" in sql
    assert "CREATE TABLE source_collection_runs" in sql
    assert "DROP TABLE source_collection_runs" in sql

