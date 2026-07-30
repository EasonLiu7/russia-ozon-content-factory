from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_insight_observation_is_reversible_current_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path("migrations/versions/0024_insight_observation.py").read_text(
        encoding="utf-8"
    )
    assert script.get_current_head() == "0026_merchandising_master_data"
    assert 'down_revision: str | None = "0023_finance_observation"' in source
    assert "def upgrade()" in source
    assert "def downgrade()" in source
