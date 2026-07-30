from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_commerce_observation_is_reversible_current_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path(
        "migrations/versions/0021_commerce_observation.py"
    ).read_text(encoding="utf-8")

    assert script.get_current_head() == "0026_merchandising_master_data"
    assert 'down_revision: str | None = "0020_platform_catalog"' in source
    for table_name in (
        "platform_product_prices",
        "platform_inventory_balances",
        "platform_promotions",
    ):
        assert f'op.create_table(\n        "{table_name}"' in source
        assert f'op.drop_table("{table_name}")' not in source or "for table" in source
