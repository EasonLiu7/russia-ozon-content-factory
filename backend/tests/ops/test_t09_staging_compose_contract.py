from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
COMPOSE_PATH = PROJECT_ROOT / "compose.staging.yaml"
CADDY_PATH = PROJECT_ROOT / "infra" / "caddy" / "Caddyfile.staging"


def test_staging_compose_uses_fixed_project_and_loopback_ports_only() -> None:
    source = COMPOSE_PATH.read_text(encoding="utf-8")

    assert "name: guangxu-erp-p0-s01-staging" in source
    assert "ports:" in source
    assert '"127.0.0.1:18080:18080"' in source
    assert '"127.0.0.1:19000:19000"' in source
    assert '"0.0.0.0:' not in source
    assert '"18080:18080"' not in source.replace('"127.0.0.1:18080:18080"', "")
    assert '"19000:19000"' not in source.replace('"127.0.0.1:19000:19000"', "")


def test_staging_compose_requires_sha_images_and_exact_environment() -> None:
    source = COMPOSE_PATH.read_text(encoding="utf-8")

    assert "${GIT_SHA:?" in source
    assert ":latest" not in source
    assert "APP_ENV: staging" in source
    assert "APP_ORIGIN: http://127.0.0.1:18080" in source
    assert "S3_PUBLIC_ENDPOINT_URL: http://127.0.0.1:19000" in source
    assert "SESSION_COOKIE_SECURE: \"false\"" in source
    assert "TRUSTED_PROXY_CIDRS: 172.31.90.10/32" in source
    assert "subnet: 172.31.90.0/24" in source
    assert "ipv4_address: 172.31.90.10" in source


def test_staging_compose_generates_secrets_on_host_and_runs_bootstrap_jobs() -> None:
    source = COMPOSE_PATH.read_text(encoding="utf-8")

    for service in (
        "secrets-init:",
        "postgres:",
        "redis:",
        "minio:",
        "migrate:",
        "minio-init:",
        "bootstrap-owner:",
        "backend:",
        "worker:",
        "scheduler:",
        "frontend:",
        "caddy:",
    ):
        assert service in source
    assert "POSTGRES_PASSWORD_FILE: /run/runtime/postgres_password" in source
    assert "MINIO_ROOT_PASSWORD_FILE: /run/runtime/minio_password" in source
    assert "/opt/guangxu-erp/p0-s01-staging/backend" in source
    assert "/opt/guangxu-erp/p0-s01-staging/frontend" in source
    assert "runtime-secrets:/run/runtime:ro" in source
    assert "uv run alembic upgrade head" in source
    assert (
        "create-owner --email staging-owner@example.invalid --allow-existing" in source
    )
    assert "latest" not in source.lower()
    assert "VITE_APP_CHANNEL: preview" in source
    assert "http://127.0.0.1:8080/login" in source


def test_staging_caddy_has_exact_app_and_upload_boundaries() -> None:
    source = CADDY_PATH.read_text(encoding="utf-8")

    assert ":18080" in source
    assert ":19000" in source
    assert "method PUT" in source
    assert "header Origin http://127.0.0.1:18080" in source
    assert "header Access-Control-Request-Method PUT" in source
    assert "header_up X-Forwarded-For {remote_host}" in source
    assert "header_down -Access-Control-Allow-Origin" in source
    assert 'Access-Control-Allow-Origin "*"' not in source
    assert "reverse_proxy minio:9000" in source
    assert "reverse_proxy frontend:8080" in source
