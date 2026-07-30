from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_operations_sync_foundation_is_the_current_reversible_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path(
        "migrations/versions/0019_operations_sync_foundation.py"
    ).read_text(encoding="utf-8")

    assert script.get_current_head() == "0019_operations_sync_foundation"
    assert 'down_revision: str | None = "0018_ops_admin_access"' in source
    for table_name in (
        "store_platform_identities",
        "platform_warehouses",
        "platform_sync_runs",
        "platform_sync_checkpoints",
        "platform_raw_snapshots",
    ):
        assert f'op.create_table(\n        "{table_name}"' in source
        assert f'op.drop_table("{table_name}")' in source

    assert "uq_stores_id_org_space" in source
    assert "fk_platform_raw_snapshots_sync_run_scope" in source
    assert "uq_platform_raw_snapshots_idempotency" in source
    assert source.index('op.drop_table("platform_raw_snapshots")') < source.index(
        'op.drop_table("platform_sync_runs")'
    )
    assert source.index('op.drop_table("platform_sync_runs")') < source.index(
        'op.drop_constraint(\n        "uq_stores_id_org_space"'
    )
