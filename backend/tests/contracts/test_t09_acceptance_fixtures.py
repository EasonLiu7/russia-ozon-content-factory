from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = PROJECT_ROOT / "docs" / "contracts" / "import-manifest.schema.json"
FIXTURE_ROOT = PROJECT_ROOT / "backend" / "tests" / "fixtures" / "imports"
MANAGEMENT_E2E_MANIFEST = (
    PROJECT_ROOT / "frontend" / "e2e" / "fixtures" / "valid-import-manifest.json"
)
SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "password",
    "presigned_url",
    "secret",
    "session",
    "token",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def walk_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        nested = {str(key).lower() for key in value}
        for child in value.values():
            nested.update(walk_keys(child))
        return nested
    if isinstance(value, list):
        nested: set[str] = set()
        for child in value:
            nested.update(walk_keys(child))
        return nested
    return set()


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schema = load_json(SCHEMA_PATH)
    return Draft202012Validator(schema, format_checker=FormatChecker())


@pytest.mark.parametrize("fixture_name", ["multi_sku_product.json", "missing_dimensions.json"])
def test_acceptance_fixture_is_valid_and_contains_no_sensitive_keys(
    validator: Draft202012Validator,
    fixture_name: str,
) -> None:
    manifest = load_json(FIXTURE_ROOT / fixture_name)

    validator.validate(manifest)

    assert walk_keys(manifest).isdisjoint(SENSITIVE_KEYS)
    assert all("example.invalid" in asset.get("source_url", "https://example.invalid") for asset in manifest["assets"])


def test_multi_sku_fixture_exercises_identity_and_low_confidence_boundaries() -> None:
    manifest = load_json(FIXTURE_ROOT / "multi_sku_product.json")
    skus = manifest["skus"]
    combinations = {
        tuple((item["name_zh"], item["value_zh"]) for item in sku["attributes"])
        for sku in skus
    }

    assert len(skus) == 4
    assert len(combinations) == 4
    assert any("supplier_sku_id" not in sku for sku in skus)
    assert any(
        attribute.get("source_locator") == "synthetic://mapping/confidence/low"
        for sku in skus
        for attribute in sku["attributes"]
    )
    assert any(not sku["asset_client_ids"] for sku in skus)


def test_missing_dimensions_fixture_has_no_size_evidence() -> None:
    manifest = load_json(FIXTURE_ROOT / "missing_dimensions.json")
    attribute_names = {
        attribute["name_zh"]
        for sku in manifest["skus"]
        for attribute in sku["attributes"]
    }

    assert "尺码" not in attribute_names
    assert "尺寸" not in attribute_names


def test_recursive_sensitive_field_is_rejected(
    validator: Draft202012Validator,
) -> None:
    manifest = load_json(FIXTURE_ROOT / "multi_sku_product.json")
    manifest["product"]["raw_attributes"][0]["token"] = "synthetic-do-not-accept"

    errors = list(validator.iter_errors(manifest))

    assert errors
    assert any("Additional properties are not allowed" in error.message for error in errors)


def test_management_e2e_manifest_is_a_real_backend_contract_fixture(
    validator: Draft202012Validator,
) -> None:
    manifest = load_json(MANAGEMENT_E2E_MANIFEST)

    validator.validate(manifest)

    assert manifest["source"]["supplier_product_id"].isdigit()
    assert walk_keys(manifest).isdisjoint(SENSITIVE_KEYS)
