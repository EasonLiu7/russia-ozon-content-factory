from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "public-deploy.sh"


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
