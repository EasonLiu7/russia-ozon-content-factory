from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_platform_catalog_is_the_current_reversible_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path(
        "migrations/versions/0020_platform_catalog.py"
    ).read_text(encoding="utf-8")

    assert script.get_current_head() == "0026_merchandising_master_data"
    assert 'down_revision: str | None = "0019_operations_sync_foundation"' in source
    for table_name in ("platform_products", "platform_product_variants"):
        assert f'op.create_table(\n        "{table_name}"' in source
        assert f'op.drop_table("{table_name}")' in source
    assert "fk_platform_product_variants_product_scope" in source
    assert source.index('op.drop_table("platform_product_variants")') < source.index(
        'op.drop_table("platform_products")'
    )
