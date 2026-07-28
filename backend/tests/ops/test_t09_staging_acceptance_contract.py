from __future__ import annotations

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "run-t09-staging-acceptance.sh"
IMAGE_BUILD_SCRIPT_PATH = PROJECT_ROOT / "scripts" / "staging-image-build.sh"
FIXTURE_PATH = PROJECT_ROOT / "frontend" / "e2e" / "fixtures" / "stagingAcceptanceFixture.ts"
SPEC_PATH = PROJECT_ROOT / "frontend" / "e2e" / "staging-flow.spec.ts"
PLAYWRIGHT_CONFIG = PROJECT_ROOT / "frontend" / "playwright.config.ts"
PACKAGE_JSON = PROJECT_ROOT / "frontend" / "package.json"


def test_hostinger_image_build_script_uses_an_exact_checkout_and_immutable_tags() -> None:
    source = IMAGE_BUILD_SCRIPT_PATH.read_text(encoding="utf-8")

    for token in (
        "set -euo pipefail",
        "/opt/guangxu-erp/p0-s01-staging",
        "^[0-9a-f]{12,40}$",
        "rev-parse HEAD",
        "docker compose",
        "build",
        "guangxu-erp-backend:${git_sha}",
        "guangxu-erp-frontend:${git_sha}",
        "STAGING_IMAGE_BUILD_PASS",
    ):
        assert token in source
    assert ":latest" not in source
    assert "git pull" not in source


def test_staging_acceptance_script_is_bounded_and_secret_safe() -> None:
    source = SCRIPT_PATH.read_text(encoding="utf-8")

    for token in (
        "set -euo pipefail",
        "--project",
        "--app-url",
        "--upload-url",
        "--git-sha",
        "guangxu-erp-p0-s01-staging",
        "http://127.0.0.1:18080",
        "http://127.0.0.1:19000",
        "^[0-9a-f]{12,40}$",
        ":latest",
        'export GIT_SHA="${git_sha}"',
        "${project_dir}/backend/tests/fixtures/imports:/backend/tests/fixtures/imports:ro",
        "${project_dir}/frontend/e2e:/app/e2e:ro",
        "STAGING_ACCEPTANCE_RUN_ID",
        "STAGING_ADMIN_PASSWORD",
        "npm run e2e:staging",
        "STAGING_ACCEPTANCE_PASS",
    ):
        assert token in source
    assert "echo ${STAGING_ADMIN_PASSWORD}" not in source
    assert "rm -rf" not in source


def test_real_browser_spec_covers_the_approved_business_flow() -> None:
    fixture = FIXTURE_PATH.read_text(encoding="utf-8")
    spec = SPEC_PATH.read_text(encoding="utf-8")
    config = PLAYWRIGHT_CONFIG.read_text(encoding="utf-8")
    package = PACKAGE_JSON.read_text(encoding="utf-8")

    assert "multi_sku_product.json" in fixture
    assert "missing_dimensions.json" in fixture
    assert "STAGING_ACCEPTANCE_RUN_ID" in fixture
    assert "supplier_product_id" in fixture
    assert "supplier_sku_id" in fixture
    for token in (
        "@staging",
        "当前业务空间",
        "俄罗斯 / Ozon",
        "新建自有商品导入",
        "选择商品清单 JSON",
        "选择商品素材文件",
        "开始导入",
        "SUCCEEDED",
        "production-config",
        "SKU_CONFIG_IDEMPOTENCY_KEY_REUSED",
        "SKU_CONFIG_VERSION_CONFLICT",
        "SKU_CONFIG_DIMENSION_EVIDENCE_REQUIRED",
        "audit-events",
        "localStorage.length",
        "sessionStorage.length",
        "JSON.stringify(selected.body)",
        "getByText(fixture.title, { exact: true })",
        'message.includes("422")',
    ):
        assert token in spec
    assert "staging-chromium" in config
    assert "http://127.0.0.1:18080" in config
    assert '"e2e:staging"' in package
