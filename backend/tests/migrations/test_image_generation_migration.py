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


def test_image_generation_migration_prepares_content_package_tenant_key() -> None:
    migration = (
        Path(__file__).parents[2]
        / "migrations"
        / "versions"
        / "0016_image_generation_assets.py"
    ).read_text(encoding="utf-8")

    unique_constraint = (
        'op.create_unique_constraint(\n'
        '        "uq_content_packages_account_id",\n'
        '        "content_packages",\n'
        '        ["account_id", "id"],\n'
        "    )"
    )
    first_image_table = 'op.create_table(\n        "image_generation_jobs"'

    assert unique_constraint in migration
    assert migration.index(unique_constraint) < migration.index(first_image_table)
    assert (
        'op.drop_constraint(\n'
        '        "uq_content_packages_account_id",\n'
        '        "content_packages",\n'
        '        type_="unique",\n'
        "    )"
    ) in migration
