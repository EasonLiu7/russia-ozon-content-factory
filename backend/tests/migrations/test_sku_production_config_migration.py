from __future__ import annotations

from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0008_sku_production_configs"


def test_sku_production_config_migration_is_registered_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == REVISION
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == "0007_import_outbox_retry"
    assert len(revision.revision) <= 32


def test_sku_production_config_offline_ddl_creates_bound_tables_and_constraints() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    assert "CREATE TABLE sku_production_configs" in ddl
    assert "CREATE TABLE production_config_commands" in ddl
    assert "fk_sku_production_configs_account_source_sku" in ddl
    assert "fk_sku_production_configs_account_source_dimension_snapshot" in ddl
    assert "uq_production_config_commands_account_key" in ddl
    assert "ck_sku_production_configs_selection_quantities" in ddl

    downgrade_output = StringIO()
    downgrade_config = Config("alembic.ini", output_buffer=downgrade_output)
    command.downgrade(downgrade_config, "0008_sku_production_configs:0007_import_outbox_retry", sql=True)
    downgrade_ddl = downgrade_output.getvalue()
    assert "DROP TABLE production_config_commands" in downgrade_ddl
    assert "DROP TABLE sku_production_configs" in downgrade_ddl
