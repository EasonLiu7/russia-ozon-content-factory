from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
COMPOSE_PATH = PROJECT_ROOT / "compose.public.yaml"
CADDY_PATH = PROJECT_ROOT / "infra" / "caddy" / "Caddyfile.public"
FRONTEND_DOCKERFILE = PROJECT_ROOT / "frontend" / "Dockerfile"


def test_public_compose_has_immutable_beta_and_preview_frontends() -> None:
    source = COMPOSE_PATH.read_text(encoding="utf-8")

    assert "name: guangxu-erp-p0-s02" in source
    assert "${GIT_SHA:?" in source
    assert ":latest" not in source
    assert "frontend-beta:" in source
    assert "frontend-preview:" in source
    assert "VITE_APP_CHANNEL: beta" in source
    assert "VITE_APP_CHANNEL: preview" in source
    assert "VITE_APP_VERSION:" in source
    assert '"80:80"' in source
    assert '"443:443"' in source
    assert "ip_range: 172.31.91.128/25" in source
    assert "ipv4_address: 172.31.91.10" in source
    assert "bootstrap-ops-admin:" in source
    assert "/etc/guangxu-erp/ops-account-password:/run/bootstrap/ops_account_password:ro" in source
    assert "create-ops-admin" in source
    assert "OPS_PASSWORD_HASH" not in source
    assert "OPS_USERNAME" not in source


def test_public_caddy_isolates_beta_from_private_routes_and_protects_preview() -> None:
    source = CADDY_PATH.read_text(encoding="utf-8")

    assert "{$BETA_DOMAIN}" in source
    assert "{$PREVIEW_DOMAIN}" in source
    assert "basic_auth" in source
    assert "{$PREVIEW_PASSWORD_HASH}" in source
    assert "@beta_private path /api/* /workspace/*" in source
    assert "respond @beta_private 404" in source
    assert "reverse_proxy frontend-beta:8080" in source
    assert "reverse_proxy frontend-preview:8080" in source
    assert 'Access-Control-Allow-Origin "*"' not in source

    ops_block = source.split("{$OPS_DOMAIN}", maxsplit=1)[1]
    assert "basic_auth" not in ops_block
    assert "reverse_proxy frontend-ops:8080" in ops_block


def test_frontend_image_is_a_static_non_dev_runtime_with_build_identity() -> None:
    source = FRONTEND_DOCKERFILE.read_text(encoding="utf-8")

    assert "ARG VITE_GIT_SHA" in source
    assert "ARG VITE_APP_VERSION" in source
    assert "ARG VITE_APP_CHANNEL" in source
    assert "npm run build" in source
    assert "nginx" in source.lower()
    assert 'CMD ["npm", "run", "dev"' not in source
