from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_merchandising_migration_is_current_reversible_head() -> None:
    source = Path(
        "migrations/versions/0026_merchandising_master_data.py"
    ).read_text(encoding="utf-8")
    assert (
        ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        == "0026_merchandising_master_data"
    )
    for table in (
        "master_products",
        "master_variants",
        "product_revisions",
        "product_sources",
        "platform_mappings",
        "pricing_quotes",
        "listing_ready_packages",
    ):
        assert f'"{table}"' in source
        assert f'op.drop_table("{table}")' in source
