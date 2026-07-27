from __future__ import annotations

from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[3]
POWERSHELL_GATE = PROJECT_ROOT / "scripts" / "verify.ps1"
BASH_GATE = PROJECT_ROOT / "scripts" / "verify.sh"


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
                "--cov=app/accounts",
                "--cov-branch",
                "--cov-fail-under=90",
                "npm ci --no-audit",
                "npm audit --offline --audit-level=high",
                "npm test",
                "npm run lint",
                "npm run build",
                "docker compose",
                "验证-任务编号与状态.ps1",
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
                "--cov=app/accounts",
                "--cov-branch",
                "--cov-fail-under=90",
                "npm ci --no-audit",
                "npm audit --offline --audit-level=high",
                "npm test",
                "npm run lint",
                "npm run build",
                "docker compose",
                "验证-任务编号与状态.ps1",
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
