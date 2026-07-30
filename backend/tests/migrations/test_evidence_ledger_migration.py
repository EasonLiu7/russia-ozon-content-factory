from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0011_evidence_ledger"


def test_evidence_ledger_is_current_head() -> None:
    assert (
        ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        == "0019_operations_sync_foundation"
    )


def test_offline_upgrade_creates_fact_ledger_and_frozen_packages() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0010_billing_resource_contracts:{REVISION}", sql=True)
    sql = output.getvalue()

    for table in (
        "product_facts",
        "fact_create_commands",
        "fact_decisions",
        "fact_packages",
    ):
        assert f"CREATE TABLE {table}" in sql
    assert "fk_product_facts_account_product" in sql
    assert "uq_fact_packages_product_version" in sql
