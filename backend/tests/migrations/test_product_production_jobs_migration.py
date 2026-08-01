from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_product_production_jobs_migration_is_reversible_head() -> None:
    source = Path("migrations/versions/0027_product_production_jobs.py").read_text(encoding="utf-8")
    assert ScriptDirectory.from_config(Config("alembic.ini")).get_current_head() == "0028_merchandising_automation"
    assert '"product_production_jobs"' in source
    assert '"product_production_job_items"' in source
    assert 'op.drop_table("product_production_job_items")' in source
    assert 'op.drop_table("product_production_jobs")' in source
    assert 'op.drop_column("master_products", "assignee_account_id")' in source
