from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0010_billing_resource_contracts"


def test_evidence_ledger_is_current_head_after_billing_contracts() -> None:
    assert (
        ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        == "0019_operations_sync_foundation"
    )


def test_offline_upgrade_creates_only_non_production_resource_contracts() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")
    command.upgrade(config, f"0009_organization_tenancy:{REVISION}", sql=True)
    sql = output.getvalue()
    for table in (
        "organization_subscriptions",
        "ai_wallet_accounts",
        "ai_ledger_entries",
        "storage_ledger_entries",
    ):
        assert f"CREATE TABLE {table}" in sql
    assert "internal-preview" in sql
    assert "00000000-0000-0000-0000-000000000110" in sql
    assert "00000000-0000-0000-0000-000000000111" in sql
    for forbidden in ("invoices", "payments", "refunds", "receivables"):
        assert forbidden not in sql.lower()
