from alembic.config import Config
from alembic.script import ScriptDirectory
from pathlib import Path


def test_fulfillment_observation_is_reversible_current_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path("migrations/versions/0022_fulfillment_observation.py").read_text(encoding="utf-8")
    assert script.get_current_head() == "0026_merchandising_master_data"
    assert 'down_revision: str | None = "0021_commerce_observation"' in source
    assert "def upgrade() -> None:" in source
    assert "def downgrade() -> None:" in source
