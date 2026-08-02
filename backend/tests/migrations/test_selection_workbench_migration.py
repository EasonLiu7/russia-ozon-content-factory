from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0029_selection_workbench"
TABLES = (
    "selection_projects",
    "selection_runs",
    "candidate_products",
    "selection_results",
)


def test_selection_workbench_is_reversible_current_head() -> None:
    assert ScriptDirectory.from_config(Config("alembic.ini")).get_current_head() == REVISION
    source = Path(f"migrations/versions/{REVISION}.py").read_text(encoding="utf-8")
    for table_name in TABLES:
        assert f'"{table_name}"' in source
        assert f'op.drop_table("{table_name}")' in source
    assert 'down_revision: str | None = "0028_merchandising_automation"' in source


def test_selection_workbench_offline_upgrade_and_downgrade() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0028_merchandising_automation:{REVISION}", sql=True)
    sql = output.getvalue()
    for table_name in TABLES:
        assert f"CREATE TABLE {table_name}" in sql

    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.downgrade(config, f"{REVISION}:0028_merchandising_automation", sql=True)
    downgrade_sql = output.getvalue()
    for table_name in TABLES:
        assert f"DROP TABLE {table_name}" in downgrade_sql
