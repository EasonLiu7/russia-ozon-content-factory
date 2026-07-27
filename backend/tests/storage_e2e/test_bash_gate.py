from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_ROOT = Path(
    os.environ.get("STORAGE_E2E_PROJECT_ROOT", Path(__file__).resolve().parents[3])
)
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "验证-T08-真实存储门禁.sh"


def _run_finalize(*, main_status: int, cleanup_status: int, residual: str = "") -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is required for the Linux/VPS storage cleanup gate")
    command = f"""
set +e
export STORAGE_E2E_SOURCE_ONLY=1
source {str(SCRIPT_PATH)!r}
docker() {{
  if [[ "$1 $2" == "compose --project-name" && "$*" == *" down "* ]]; then
    return {cleanup_status}
  fi
  if [[ "$1 $2" == "image inspect" ]]; then
    return 1
  fi
  if [[ "$1 $2" == "ps --all" ]]; then
    printf '%s' {residual!r}
    return 0
  fi
  if [[ "$1 $2" == "network ls" || "$1 $2" == "volume ls" ]]; then
    return 0
  fi
  return 0
}}
export STORAGE_E2E_CONTROL_TOKEN='DO-NOT-PRINT-SECRET'
trap finalize EXIT
exit {main_status}
"""
    return subprocess.run(
        [bash, "-c", command],
        capture_output=True,
        check=False,
        text=True,
    )


def test_finalize_preserves_main_failure_and_still_checks_residuals() -> None:
    result = _run_finalize(main_status=7, cleanup_status=0)

    assert result.returncode == 7
    assert "T08_STORAGE_E2E_STAGE_CLEANUP" in result.stdout
    assert "T08_STORAGE_E2E_STAGE_RESIDUALS" in result.stdout
    assert "DO-NOT-PRINT-SECRET" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("cleanup_status", "residual"),
    [(9, ""), (0, "container-id")],
)
def test_finalize_fails_when_cleanup_fails_or_residuals_remain(
    cleanup_status: int,
    residual: str,
) -> None:
    result = _run_finalize(
        main_status=0,
        cleanup_status=cleanup_status,
        residual=residual,
    )

    assert result.returncode != 0
    assert "T08_STORAGE_E2E_PASS" not in result.stdout
    assert "DO-NOT-PRINT-SECRET" not in result.stdout + result.stderr
