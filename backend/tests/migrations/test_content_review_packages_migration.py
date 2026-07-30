from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

REVISION = "0015_content_review_packages"


def test_content_review_packages_is_current_head() -> None:
    assert (
        ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        == "0019_operations_sync_foundation"
    )


def test_content_review_packages_offline_upgrade_and_downgrade() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0014_content_drafts:{REVISION}", sql=True)
    command.downgrade(config, f"{REVISION}:0014_content_drafts", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE content_reviews" in sql
    assert "CREATE TABLE content_packages" in sql
    assert "DROP TABLE content_packages" in sql
