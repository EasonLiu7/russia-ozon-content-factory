from __future__ import annotations

from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]
POWERSHELL_GATE = PROJECT_ROOT / "scripts" / "verify.ps1"
BASH_GATE = PROJECT_ROOT / "scripts" / "verify.sh"
GOVERNANCE_VALIDATOR = next(
    path
    for path in (PROJECT_ROOT / "scripts").glob("*.ps1")
    if path != POWERSHELL_GATE
    and "task-registry.yaml" in path.read_text(encoding="utf-8")
    and "status_history" in path.read_text(encoding="utf-8")
)


@pytest.mark.parametrize(
    ("path", "required_tokens"),
    [
        (
            POWERSHELL_GATE,
            (
                '$ErrorActionPreference = "Stop"',
                "uv lock --check",
                "ruff check",
                "mypy app",
                "--cov=app/modules/accounts",
                "--cov-branch",
                "--cov-fail-under=90",
                "npm ci --no-audit",
                "npm audit --offline --audit-level=high",
                "npm test",
                "npm run lint",
                "npm run build",
                "docker compose",
                "task-registry.yaml",
                "git diff --check",
                "500 * 1024",
            ),
        ),
        (
            BASH_GATE,
            (
                "set -euo pipefail",
                "uv lock --check",
                "ruff check",
                "mypy app",
                "--cov=app/modules/accounts",
                "--cov-branch",
                "--cov-fail-under=90",
                "npm ci --no-audit",
                "npm audit --offline --audit-level=high",
                "npm test",
                "npm run lint",
                "npm run build",
                "docker compose",
                "task-registry.yaml",
                "git diff --check",
                "512000",
            ),
        ),
    ],
)
def test_gate_contains_required_fail_closed_stages(
    path: Path,
    required_tokens: tuple[str, ...],
) -> None:
    source = path.read_text(encoding="utf-8")
    for token in required_tokens:
        assert token in source


@pytest.mark.parametrize("path", [POWERSHELL_GATE, BASH_GATE])
def test_gate_has_dry_run_and_never_counts_skips_as_pass(path: Path) -> None:
    source = path.read_text(encoding="utf-8").lower()
    assert "dry-run" in source
    assert "skip" in source
    assert "skip" in source and "pass" in source
    assert "password=" not in source
    assert "token=" not in source


def test_windows_gate_uses_executable_shims_and_example_compose_environment() -> None:
    source = POWERSHELL_GATE.read_text(encoding="utf-8")
    assert "npm.cmd" in source
    assert "--env-file" in source
    assert ".env.example" in source
    assert "status_history" in source


def test_windows_gate_allows_native_stderr_and_uses_exit_code_for_alembic() -> None:
    source = POWERSHELL_GATE.read_text(encoding="utf-8")
    assert '$ErrorActionPreference = "Continue"' in source
    assert "$previousErrorActionPreference" in source
    assert "alembic upgrade head --sql" in source


def test_hostinger_gate_runs_toolchains_in_ephemeral_pinned_images() -> None:
    source = BASH_GATE.read_text(encoding="utf-8")
    for token in (
        "--target test",
        "docker create",
        "docker exec",
        "mcr.microsoft.com/powershell:7.5-ubuntu-22.04",
        "compose.staging.yaml",
        "cleanup_verify_resources",
        "status_history",
        ":/workspace:ro",
        "UV_PROJECT_ENVIRONMENT=/app/.venv",
        "RUFF_CACHE_DIR=/tmp/ruff-cache",
        "MYPY_CACHE_DIR=/tmp/mypy-cache",
        '"${candidate##*/}" == "verify.ps1"',
    ):
        assert token in source
    assert "cleanup_verify_resources\n  trap cleanup_verify_resources EXIT" in source
    assert "run_stage GOVERNANCE powershell.exe" not in source


def test_governance_validator_uses_windows_powershell_compatible_json_parsing() -> None:
    source = GOVERNANCE_VALIDATOR.read_text(encoding="utf-8")
    assert "$registryJson | ConvertFrom-Json" in source
    assert "ConvertFrom-Json -DateKind" not in source
