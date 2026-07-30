from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.modules.accounts.models import Account


def test_ops_admin_access_is_a_denied_by_default_system_flag() -> None:
    column = Account.__table__.c.is_ops_admin

    assert column.nullable is False
    assert str(column.server_default.arg) == "false"


def test_ops_admin_migration_is_the_current_head_and_is_reversible() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    source = Path("migrations/versions/0018_ops_admin_access.py").read_text(
        encoding="utf-8"
    )

    assert script.get_current_head() == "0019_operations_sync_foundation"
    assert 'op.add_column("accounts"' in source
    assert 'op.drop_column("accounts", "is_ops_admin")' in source
