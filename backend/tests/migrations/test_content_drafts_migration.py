from io import StringIO
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

REVISION = "0014_content_drafts"
CURRENT_HEAD = "0019_operations_sync_foundation"


def test_content_drafts_is_current_head() -> None:
    assert ScriptDirectory.from_config(Config("alembic.ini")).get_current_head() == CURRENT_HEAD


def test_content_drafts_offline_upgrade_and_downgrade() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0013_source_collection_rules:{REVISION}", sql=True)
    command.downgrade(config, f"{REVISION}:0013_source_collection_rules", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE content_drafts" in sql
    assert "DROP TABLE content_drafts" in sql
