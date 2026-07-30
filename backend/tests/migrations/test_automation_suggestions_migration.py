from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_automation_suggestions_is_reversible_current_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path("migrations/versions/0025_automation_suggestions.py").read_text(
        encoding="utf-8"
    )
    assert script.get_current_head() == "0025_automation_suggestions"
    assert 'down_revision: str | None = "0024_insight_observation"' in source
    assert "execution_enabled" in source
    assert "external_write" in source
    assert "def downgrade()" in source
