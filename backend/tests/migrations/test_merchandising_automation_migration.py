from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0028_merchandising_automation"
CURRENT_HEAD = "0029_selection_workbench"


def test_merchandising_automation_is_reversible_current_head() -> None:
    assert ScriptDirectory.from_config(Config("alembic.ini")).get_current_head() == CURRENT_HEAD
    source = Path(f"migrations/versions/{REVISION}.py").read_text(encoding="utf-8")
    assert '"product_source_revisions"' in source
    assert 'op.drop_table("product_source_revisions")' in source
    assert '"pricing_policies"' in source
    assert '"pricing_shipping_rates"' in source
    assert '"pricing_overrides"' in source
    assert 'op.drop_table("pricing_policies")' in source
    assert 'op.drop_column("master_products", "automation_json")' in source


def test_merchandising_automation_offline_upgrade_and_downgrade() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0027_product_production_jobs:{REVISION}", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE product_source_revisions" in sql
    assert "CREATE TABLE pricing_policies" in sql
    assert "CREATE TABLE pricing_shipping_rates" in sql
    assert "CREATE TABLE pricing_overrides" in sql
    assert "ALTER TABLE master_products ADD COLUMN automation_json" in sql

    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.downgrade(config, f"{REVISION}:0027_product_production_jobs", sql=True)
    downgrade_sql = output.getvalue()
    assert "DROP TABLE pricing_overrides" in downgrade_sql
    assert "DROP TABLE pricing_shipping_rates" in downgrade_sql
    assert "DROP TABLE pricing_policies" in downgrade_sql
    assert "DROP TABLE product_source_revisions" in downgrade_sql
