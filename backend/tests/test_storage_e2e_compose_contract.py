from __future__ import annotations

import json
import os
from pathlib import Path


PROJECT_ROOT = Path(
    os.environ.get("STORAGE_E2E_PROJECT_ROOT", Path(__file__).resolve().parents[2])
)
COMPOSE_PATH = PROJECT_ROOT / "compose.storage-e2e.yaml"
CADDY_PATH = PROJECT_ROOT / "infra" / "caddy" / "Caddyfile.storage-e2e"


def _compose() -> dict[str, object]:
    return json.loads(COMPOSE_PATH.read_text(encoding="utf-8"))


def test_storage_e2e_stack_contains_only_the_approved_services() -> None:
    services = _compose()["services"]

    assert isinstance(services, dict)
    assert set(services) == {"minio", "minio-init", "backend", "frontend", "caddy"}
    assert not {"postgres", "redis", "worker", "scheduler"} & set(services)


def test_host_ports_are_loopback_only_and_frontend_has_no_storage_credentials() -> None:
    services = _compose()["services"]
    assert isinstance(services, dict)

    for service in services.values():
        assert isinstance(service, dict)
        for port in service.get("ports", []):
            assert isinstance(port, str)
            assert port.startswith("127.0.0.1:")

    frontend = services["frontend"]
    assert isinstance(frontend, dict)
    environment = frontend.get("environment", {})
    assert isinstance(environment, dict)
    assert not any(str(name).startswith(("S3_", "MINIO_")) for name in environment)


def test_storage_e2e_contract_uses_fixed_origins_endpoints_and_ttl() -> None:
    services = _compose()["services"]
    assert isinstance(services, dict)
    backend = services["backend"]
    caddy = services["caddy"]
    minio = services["minio"]
    assert isinstance(backend, dict)
    assert isinstance(caddy, dict)
    assert isinstance(minio, dict)

    environment = backend["environment"]
    assert isinstance(environment, dict)
    assert environment["APP_ORIGIN"] == "http://127.0.0.1:18080"
    assert environment["S3_ENDPOINT_URL"] == "http://minio:9000"
    assert environment["S3_PUBLIC_ENDPOINT_URL"] == "http://127.0.0.1:19000"
    assert environment["S3_PRESIGN_SECONDS"] == "3"
    assert caddy["ports"] == [
        "127.0.0.1:18080:18080",
        "127.0.0.1:18081:18081",
        "127.0.0.1:19000:19000",
    ]
    assert "ports" not in minio


def test_caddy_upload_contract_requires_exact_put_origin_and_headers() -> None:
    caddyfile = CADDY_PATH.read_text(encoding="utf-8")
    upload_matcher = caddyfile.split("@allowed_upload {", 1)[1].split("}", 1)[0]
    preflight_matcher = caddyfile.split("@allowed_preflight {", 1)[1].split("}", 1)[0]

    assert "method PUT" in upload_matcher
    assert "header Origin http://127.0.0.1:18080" in upload_matcher
    assert "header Origin http://127.0.0.1:18080" in preflight_matcher
    assert "header Access-Control-Request-Method PUT" in preflight_matcher
    assert (
        r"(?i)^content-type,\s*if-none-match,\s*x-amz-checksum-sha256$"
        in preflight_matcher
    )
    assert 'Access-Control-Allow-Origin "*"' not in caddyfile
    assert 'Access-Control-Allow-Methods "*"' not in caddyfile
    assert 'Access-Control-Allow-Headers "*"' not in caddyfile
