from pathlib import Path


def test_image_generation_migration_is_linear_and_creates_all_tables() -> None:
    migration = (
        Path(__file__).parents[2]
        / "migrations"
        / "versions"
        / "0016_image_generation_assets.py"
    ).read_text(encoding="utf-8")

    assert 'revision: str = "0016_image_generation_assets"' in migration
    assert 'down_revision: str | None = "0015_content_review_packages"' in migration
    for table in (
        "image_generation_jobs",
        "generated_image_assets",
        "image_asset_reviews",
        "image_asset_packages",
    ):
        assert f'op.create_table(\n        "{table}"' in migration
