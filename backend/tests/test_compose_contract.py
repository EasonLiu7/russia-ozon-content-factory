from pathlib import Path

import yaml


COMPOSE_FILE = Path(__file__).resolve().parents[2] / "compose.yaml"
CADDY_FILE = Path(__file__).resolve().parents[2] / "infra" / "caddy" / "Caddyfile"
APPLICATION_SERVICES = frozenset({"backend", "worker", "scheduler"})


def _load_compose() -> dict[str, object]:
    loaded = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_backend_environment_anchor_contains_all_runtime_settings_and_is_shared() -> None:
    compose = _load_compose()
    environment = compose["x-backend-environment"]
    services = compose["services"]
    assert isinstance(environment, dict)
    assert isinstance(services, dict)

    for name in (
        "DATABASE_URL",
        "REDIS_URL",
        "APP_ENV",
        "APP_ORIGIN",
        "SESSION_TTL_SECONDS",
        "SESSION_COOKIE_SECURE",
        "TRUSTED_PROXY_CIDRS",
        "S3_ENDPOINT_URL",
        "S3_PUBLIC_ENDPOINT_URL",
        "S3_BUCKET",
        "S3_REGION",
        "S3_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY",
    ):
        assert environment[name] == f"${{{name}:?set {name} in .env}}"

    for service_name in APPLICATION_SERVICES:
        assert services[service_name]["environment"] == environment


def test_compose_exposes_public_s3_endpoint_and_presign_ttl_only_to_backend_services() -> None:
    compose = _load_compose()
    environment = compose["x-backend-environment"]
    services = compose["services"]
    assert isinstance(environment, dict)
    assert isinstance(services, dict)

    assert environment["S3_PUBLIC_ENDPOINT_URL"] == (
        "${S3_PUBLIC_ENDPOINT_URL:?set S3_PUBLIC_ENDPOINT_URL in .env}"
    )
    assert environment["S3_PRESIGN_SECONDS"] == "${S3_PRESIGN_SECONDS:-900}"
    for service_name in APPLICATION_SERVICES:
        assert services[service_name]["environment"] == environment
    assert "S3_PUBLIC_ENDPOINT_URL" not in (services["frontend"].get("environment") or {})
    assert "S3_ACCESS_KEY_ID" not in (services["frontend"].get("environment") or {})


def test_application_environment_is_not_exposed_to_frontend_or_minio() -> None:
    compose = _load_compose()
    environment = compose["x-backend-environment"]
    services = compose["services"]
    assert isinstance(environment, dict)
    assert isinstance(services, dict)

    application_environment_keys = set(environment)
    for service_name, service in services.items():
        if service_name in APPLICATION_SERVICES:
            continue
        service_environment = service.get("environment") or {}
        assert service_environment != environment
        assert not application_environment_keys.intersection(service_environment)

    assert "ports" not in services["minio"]


def test_compose_assigns_caddy_the_only_trusted_proxy_address() -> None:
    compose = _load_compose()
    services = compose["services"]
    networks = compose["networks"]

    assert "TRUSTED_PROXY_CIDRS=172.30.0.10/32" in (
        Path(__file__).resolve().parents[2] / ".env.example"
    ).read_text(encoding="utf-8")
    assert services["caddy"]["networks"]["default"]["ipv4_address"] == "172.30.0.10"
    assert networks["default"]["ipam"]["config"] == [{"subnet": "172.30.0.0/24"}]
    assert "header_up X-Forwarded-For {remote_host}" in CADDY_FILE.read_text(
        encoding="utf-8"
    )


def test_frontend_compose_uses_the_static_runtime_and_build_identity() -> None:
    compose = _load_compose()
    frontend = compose["services"]["frontend"]
    build_args = frontend["build"]["args"]

    assert build_args["VITE_GIT_SHA"] == "${GIT_SHA:?set GIT_SHA in .env}"
    assert build_args["VITE_APP_VERSION"] == "${APP_VERSION:?set APP_VERSION in .env}"
    assert build_args["VITE_APP_CHANNEL"] == "${APP_CHANNEL:-preview}"
    assert "reverse_proxy frontend:8080" in CADDY_FILE.read_text(encoding="utf-8")
