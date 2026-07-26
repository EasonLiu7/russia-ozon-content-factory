from __future__ import annotations

from io import StringIO
from runpy import run_path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.modules.production.models import SkuProductionConfig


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
    assert "ck_sku_production_configs_dimension_evidence_digest" in ddl
    assert "lower(dimension_evidence_digest) = dimension_evidence_digest" in ddl

    downgrade_output = StringIO()
    downgrade_config = Config("alembic.ini", output_buffer=downgrade_output)
    command.downgrade(downgrade_config, "0008_sku_production_configs:0007_import_outbox_retry", sql=True)
    downgrade_ddl = downgrade_output.getvalue()
    assert "DROP TABLE production_config_commands" in downgrade_ddl
    assert "DROP TABLE sku_production_configs" in downgrade_ddl


def test_orm_and_migration_share_the_dimension_evidence_digest_check() -> None:
    orm_constraint = next(
        constraint
        for constraint in SkuProductionConfig.__table__.constraints
        if constraint.name == "ck_sku_production_configs_dimension_evidence_digest"
    )
    migration = run_path("migrations/versions/0008_sku_production_configs.py")

    assert str(orm_constraint.sqltext) == migration["DIMENSION_EVIDENCE_DIGEST_CHECK"]
