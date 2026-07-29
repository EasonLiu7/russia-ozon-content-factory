from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "run-p0-s02-public-acceptance.sh"
COMPOSE_PATH = PROJECT_ROOT / "compose.public.yaml"
CADDY_PATH = PROJECT_ROOT / "infra" / "caddy" / "Caddyfile.public"
MIGRATION_SCRIPT_PATH = PROJECT_ROOT / "scripts" / "public-data-migrate.sh"


def test_public_acceptance_requires_four_https_urls_and_fixed_sha() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    for token in (
        "--project",
        "--git-sha",
        "--beta-url",
        "--preview-url",
        "--app-url",
        "--ops-url",
        "https://",
        "/api/v1/meta/build",
        "billing/overview",
        "X-Business-Space-ID",
        "PUBLIC_ACCEPTANCE_PASS",
    ):
        assert token in source
    assert "latest" in source
    assert "127.0.0.1" not in source
    assert "http://" not in source


def test_public_compose_and_caddy_define_all_four_isolated_channels() -> None:
    compose = COMPOSE_PATH.read_text(encoding="utf-8")
    caddy = CADDY_PATH.read_text(encoding="utf-8")

    for service in (
        "frontend-beta:",
        "frontend-preview:",
        "frontend-app:",
        "frontend-ops:",
        "backend-preview:",
        "backend-app:",
        "backend-ops:",
        "postgres:",
        "redis:",
        "minio:",
        "worker:",
        "scheduler:",
    ):
        assert service in compose
    for domain in ("BETA_DOMAIN", "PREVIEW_DOMAIN", "APP_DOMAIN", "OPS_DOMAIN"):
        assert domain in caddy
    assert ":latest" not in compose
    assert "basic_auth" in caddy
    assert "respond @beta_private 404" in caddy
    assert "reverse_proxy backend-app:8000" in caddy
    assert "reverse_proxy backend-ops:8000" in caddy


def test_public_data_migration_is_empty_target_only_and_digest_verified() -> None:
    source = MIGRATION_SCRIPT_PATH.read_text(encoding="utf-8")

    for token in (
        "--confirm-empty-target",
        "/var/backups/guangxu-erp/p0-s01-staging",
        "postgres.dump",
        "minio-data.tar.gz",
        "sha256",
        "pg_restore",
        "pg_isready",
        "SELECT count(*) FROM pg_tables",
        "mc mirror",
        "0010_billing_resource_contracts",
        "PUBLIC_DATA_MIGRATION_PASS",
    ):
        assert token in source
    assert "alembic downgrade" not in source
    assert "rm -rf" not in source
