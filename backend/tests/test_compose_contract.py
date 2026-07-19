from pathlib import Path


COMPOSE_FILE = Path(__file__).resolve().parents[2] / "compose.yaml"
CADDY_FILE = Path(__file__).resolve().parents[2] / "infra" / "caddy" / "Caddyfile"


def test_backend_receives_all_authentication_security_settings() -> None:
    content = COMPOSE_FILE.read_text(encoding="utf-8")
    backend = content.split("  backend:", maxsplit=1)[1].split("  worker:", maxsplit=1)[0]

    for name in (
        "APP_ENV",
        "APP_ORIGIN",
        "SESSION_TTL_SECONDS",
        "SESSION_COOKIE_SECURE",
        "TRUSTED_PROXY_CIDRS",
        "S3_REGION",
        "S3_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY",
    ):
        assert f"{name}: ${{{name}:?set {name} in .env}}" in backend


def test_s3_credentials_are_backend_only_and_minio_is_not_host_published() -> None:
    content = COMPOSE_FILE.read_text(encoding="utf-8")
    backend = content.split("  backend:", maxsplit=1)[1].split("  worker:", maxsplit=1)[0]
    worker = content.split("  worker:", maxsplit=1)[1].split("  frontend:", maxsplit=1)[0]
    minio = content.split("  minio:", maxsplit=1)[1].split("  backend:", maxsplit=1)[0]

    for name in ("S3_REGION", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"):
        assert f"{name}: ${{{name}:?set {name} in .env}}" in backend
        assert name not in worker
    assert "ports:" not in minio


def test_compose_assigns_caddy_the_only_trusted_proxy_address() -> None:
    content = COMPOSE_FILE.read_text(encoding="utf-8")

    assert "TRUSTED_PROXY_CIDRS=172.30.0.10/32" in (
        Path(__file__).resolve().parents[2] / ".env.example"
    ).read_text(encoding="utf-8")
    assert "ipv4_address: 172.30.0.10" in content
    assert "subnet: 172.30.0.0/24" in content
    assert "header_up X-Forwarded-For {remote_host}" in CADDY_FILE.read_text(
        encoding="utf-8"
    )
