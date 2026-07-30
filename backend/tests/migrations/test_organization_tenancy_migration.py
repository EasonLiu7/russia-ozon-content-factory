from io import StringIO

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


REVISION = "0009_organization_tenancy"


def test_organization_tenancy_is_current_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    assert script.get_current_head() == "0019_operations_sync_foundation"


def test_offline_upgrade_contains_internal_tenant_and_all_business_tables() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")

    command.upgrade(config, f"0008_sku_production_configs:{REVISION}", sql=True)

    sql = output.getvalue()
    assert "00000000-0000-0000-0000-000000000101" in sql
    assert "00000000-0000-0000-0000-000000000102" in sql
    assert "guangxu-internal" in sql
    assert "ru-ozon" in sql
    assert "CREATE TABLE organizations" in sql
    assert "CREATE TABLE organization_memberships" in sql
    assert "CREATE TABLE business_spaces" in sql
    for table_name in (
        "upload_batches",
        "upload_items",
        "source_products",
        "capture_snapshots",
        "assets",
        "skus",
        "import_jobs",
        "sku_production_configs",
        "production_config_commands",
    ):
        assert f"ALTER TABLE {table_name} ADD COLUMN organization_id UUID" in sql
    assert "uq_upload_batches_org_account_idempotency" in sql
    assert "uq_import_jobs_org_account_idempotency" in sql
    assert "uq_production_config_commands_org_account_key" in sql


def test_downgrade_sql_removes_tenant_columns_before_organization_tables() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://unused")

    command.downgrade(config, f"{REVISION}:0008_sku_production_configs", sql=True)

    sql = output.getvalue()
    assert sql.index("DROP COLUMN organization_id") < sql.index(
        "DROP TABLE organizations"
    )
