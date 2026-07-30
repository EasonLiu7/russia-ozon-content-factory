from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "public-deploy.sh"
COMPOSE_PATH = PROJECT_ROOT / "compose.public.yaml"


def test_public_deploy_is_sha_pinned_and_preflighted() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    assert "set -euo pipefail" in source
    assert "preflight" in source
    assert "deploy" in source
    assert "verify" in source
    assert "rollback" in source
    assert "compose.public.yaml" in source
    assert "git rev-parse --verify" in source
    assert "docker compose" in source
    assert "caddy validate" in source
    assert "beta.yesri.fun" in source
    assert "preview.yesri.fun" in source
    assert "rm -rf" not in source
    assert ":latest" not in source


def test_public_deploy_requires_secrets_outside_the_repository() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    assert "/opt/guangxu-erp/public" in source
    assert "/etc/guangxu-erp/public.env" in source
    assert "PREVIEW_PASSWORD_HASH" in source
    assert "chmod 600" in source
    assert "--dry-run" in source


def test_public_compose_reads_ai_image_key_from_a_root_owned_file() -> None:
    source = COMPOSE_PATH.read_text(encoding="utf-8")

    assert "/etc/guangxu-erp/ai-image-api-key:/run/provider-secrets/ai_image_api_key:ro" in source
    assert 'export AI_IMAGE_API_KEY="$$(cat /run/provider-secrets/ai_image_api_key)"' in source
    assert "AI_IMAGE_API_KEY:" not in source
    assert 'AI_IMAGE_ENABLED: "${AI_IMAGE_ENABLED:-false}"' in source
    assert 'AI_IMAGE_BASE_URL: "${AI_IMAGE_BASE_URL:-https://zl.yyapi.cloud/v1}"' in source
    assert 'AI_IMAGE_TIMEOUT_SECONDS: "${AI_IMAGE_TIMEOUT_SECONDS:-300}"' in source


def test_public_compose_preserves_ai_image_key_mount_when_a_service_overrides_volumes() -> None:
    source = COMPOSE_PATH.read_text(encoding="utf-8")
    bootstrap_ops_admin = source.split("  bootstrap-ops-admin:", maxsplit=1)[1].split(
        "  backend-preview:",
        maxsplit=1,
    )[0]

    assert (
        "/etc/guangxu-erp/ai-image-api-key:/run/provider-secrets/ai_image_api_key:ro"
        in bootstrap_ops_admin
    )


def test_public_preflight_requires_ai_image_key_only_when_enabled() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    assert 'readonly AI_IMAGE_KEY_FILE="/etc/guangxu-erp/ai-image-api-key"' in source
    assert 'if [[ "${AI_IMAGE_ENABLED:-false}" == "true" ]]; then' in source
    assert '[[ -s "${AI_IMAGE_KEY_FILE}" ]]' in source
    assert 'run chmod 600 "${AI_IMAGE_KEY_FILE}"' in source


def test_public_compose_and_preflight_keep_ozon_credentials_in_root_owned_files() -> None:
    compose = COMPOSE_PATH.read_text(encoding="utf-8")
    deploy = SCRIPT_PATH.read_text(encoding="utf-8")

    assert "/etc/guangxu-erp/ozon-client-id:/run/provider-secrets/ozon_client_id:ro" in compose
    assert "/etc/guangxu-erp/ozon-api-key:/run/provider-secrets/ozon_api_key:ro" in compose
    assert 'export OZON_CLIENT_ID="$$(cat /run/provider-secrets/ozon_client_id)"' in compose
    assert 'export OZON_API_KEY="$$(cat /run/provider-secrets/ozon_api_key)"' in compose
    assert "OZON_CLIENT_ID:" not in compose
    assert "OZON_API_KEY:" not in compose
    assert 'readonly OZON_CLIENT_ID_FILE="/etc/guangxu-erp/ozon-client-id"' in deploy
    assert 'readonly OZON_API_KEY_FILE="/etc/guangxu-erp/ozon-api-key"' in deploy
    assert 'if [[ "${OZON_READ_ENABLED:-false}" == "true" ]]; then' in deploy


def test_public_deploy_preserves_the_caller_pinned_sha_over_runtime_env() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    assert 'readonly requested_git_sha="${GIT_SHA:-}"' in source
    assert 'readonly requested_rollback_sha="${ROLLBACK_SHA:-}"' in source
    assert 'deploy_sha "${requested_git_sha}"' in source
    assert 'export GIT_SHA="${requested_git_sha}"' in source
    assert 'deploy_sha "${requested_rollback_sha}"' in source
    assert 'export GIT_SHA="${requested_rollback_sha}"' in source


def test_public_verify_function_validates_its_own_candidate_sha() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    verify_body = source.split("verify() {", maxsplit=1)[1].split(
        "\n}\n",
        maxsplit=1,
    )[0]

    assert 'local candidate="${GIT_SHA:?verify requires GIT_SHA}"' in verify_body
    assert 'validate_sha "${candidate}"' in verify_body


def test_public_deploy_persists_only_the_verified_sha_for_manager_operations() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    deploy_case = source.split("  deploy)", maxsplit=1)[1].split("  verify)", maxsplit=1)[0]
    rollback_case = source.split("  rollback)", maxsplit=1)[1].split("  *)", maxsplit=1)[0]

    assert "persist_git_sha()" in source
    assert 'persist_git_sha "${requested_git_sha}"' in deploy_case
    assert deploy_case.index("verify") < deploy_case.index("persist_git_sha")
    assert 'persist_git_sha "${requested_rollback_sha}"' in rollback_case
    assert rollback_case.index("verify") < rollback_case.index("persist_git_sha")
