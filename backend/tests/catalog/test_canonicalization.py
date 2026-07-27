from copy import deepcopy
from typing import Callable

import pytest

from app.modules.catalog.canonicalization import (
    CatalogManifestError,
    canonicalize_attributes,
    canonicalize_manifest,
    canonicalize_source_url,
    sku_attribute_digest,
)
from app.modules.catalog.types import (
    AssetKind,
    CandidateStatus,
    CaptureOutcome,
    CatalogErrorCode,
    CorrectionDecisionType,
    MappingSource,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)


def minimal_manifest() -> dict[str, object]:
    return {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html?trace=drop#part",
            "supplier_product_id": "123456",
            "captured_at": "2026-07-20T01:00:00Z",
            "collector_version": "collector-1",
        },
        "product": {
            "title_zh": " Cafe\u0301 商品 ",
            "raw_attributes": [
                {"name_zh": " 尺寸 ", "value_zh": " 大 ", "source_locator": " row-2 "},
                {"name_zh": " 颜色 ", "value_zh": " 红色 ", "source_locator": " row-1 "},
            ],
        },
        "skus": [
            {
                "supplier_sku_id": "sku-1",
                "supplier_sku_name_zh": " 红色款 ",
                "attributes": [{"name_zh": "颜色", "value_zh": "红色"}],
                "asset_client_ids": ["img-1"],
            }
        ],
        "assets": [
            {
                "client_id": "img-1",
                "kind": "product_image",
                "filename": "product.jpg",
                "sha256": "a" * 64,
                "content_type": "image/jpeg",
                "byte_size": 123,
                "source_url": "https://cdn.example.com/p.jpg?signature=drop#fragment",
                "width_px": 800,
                "height_px": 800,
            }
        ],
    }


def test_public_enums_use_the_approved_stable_values() -> None:
    assert {item.value for item in CatalogErrorCode} == {
        "CATALOG_CONTRACT_INVALID",
        "CATALOG_ACCOUNT_SCOPE_MISMATCH",
        "CATALOG_UPLOAD_NOT_CONFIRMED",
        "CATALOG_SEMANTIC_DIGEST_CONFLICT",
        "CATALOG_SKU_IDENTITY_REVIEW_REQUIRED",
        "CATALOG_SNAPSHOT_IMMUTABLE",
        "CATALOG_VERSION_CONFLICT",
    }
    assert {item.value for item in SnapshotStatus} == {"DRAFT", "CONFIRMED"}
    assert {item.value for item in CaptureOutcome} == {
        "PENDING", "CREATED_SNAPSHOT", "REUSED_SNAPSHOT", "FAILED"
    }
    assert {item.value for item in AssetKind} == {
        "product_image", "detail_image", "instruction_image", "sku_image", "package_image"
    }
    assert {item.value for item in SkuIdentityKind} == {
        "SUPPLIER_ID", "ATTRIBUTE_DIGEST", "MANUAL_CANONICAL"
    }
    assert {item.value for item in SkuLifecycleStatus} == {
        "ACTIVE", "REVIEW_REQUIRED", "MISSING_LATEST", "RETIRED_CONFIRMED"
    }
    assert {item.value for item in MappingSource} == {
        "MANIFEST_EXPLICIT", "INFERRED_CANDIDATE"
    }
    assert {item.value for item in CandidateStatus} == {
        "PENDING", "CONFIRMED_SAME", "CONFIRMED_DIFFERENT"
    }
    assert {item.value for item in CorrectionDecisionType} == {
        "ASSET_INCLUDE", "ASSET_EXCLUDE", "ASSET_RECLASSIFY", "SKU_MAPPING_CONFIRM",
        "SKU_MAPPING_REJECT", "SKU_STATUS_CHANGE", "CORRECTION_REVOKE",
    }


def test_canonicalize_source_url_requires_safe_absolute_https_and_removes_runtime_parts() -> None:
    assert canonicalize_source_url(
        "https://example.com/path/to/image.jpg?token=redacted#preview"
    ) == "https://example.com/path/to/image.jpg"


def test_canonicalize_source_url_accepts_pchar_and_canonicalizes_unicode_path() -> None:
    assert canonicalize_source_url(
        "https://example.com/a-._~!$&'()*+,;=:@/目录/Cafe\u0301%2fname.jpg?bad=%GG ^#drop"
    ) == (
        "https://example.com/a-._~!$&'()*+,;=:@/"
        "%E7%9B%AE%E5%BD%95/Caf%C3%A9%2Fname.jpg"
    )


def test_canonicalize_source_url_ignores_rejected_characters_in_removed_runtime_parts() -> None:
    assert canonicalize_source_url(
        "https://example.com/image.jpg?bad=%GG ^\\\x1f#also-bad-%"
    ) == "https://example.com/image.jpg"


@pytest.mark.parametrize(
    "value",
    [
        "http://example.com/image.jpg",
        "//example.com/image.jpg",
        "https://user:password@example.com/image.jpg",
        "https://not a valid host/image.jpg",
        "https://example.com/%",
        "https://example.com/%GG",
        "https://example.com/image^name.jpg",
        "https://example.com/image\\name.jpg",
        "https://example.com/image name.jpg",
        "https://example.com/image\x1fname.jpg",
        "https://example^.com/image.jpg",
        "https://[2001:db8::1/image.jpg",
        "https://example.com:99999/image.jpg",
    ],
)
def test_canonicalize_source_url_fails_closed(value: str) -> None:
    with pytest.raises(CatalogManifestError) as captured:
        canonicalize_source_url(value)
    assert captured.value.code is CatalogErrorCode.CONTRACT_INVALID
    assert value not in str(captured.value)


def test_attributes_are_nfc_trimmed_sorted_and_do_not_mutate_input() -> None:
    original = [
        {"name_zh": " 颜色 ", "value_zh": " Cafe\u0301 ", "source_locator": " row-2 "},
        {"name_zh": " 尺寸 ", "value_zh": " 大 ", "source_locator": " row-1 "},
    ]
    before = deepcopy(original)
    result = canonicalize_attributes(original)
    assert result == [
        {"name_zh": "尺寸", "value_zh": "大", "source_locator": "row-1"},
        {"name_zh": "颜色", "value_zh": "Café", "source_locator": "row-2"},
    ]
    assert original == before
    assert sku_attribute_digest(original) == sku_attribute_digest(list(reversed(original)))


def test_manifest_persistence_is_stable_when_duplicate_semantic_attributes_are_reordered() -> None:
    original = minimal_manifest()
    product = original["product"]
    assert isinstance(product, dict)
    product["raw_attributes"] = [
        {"name_zh": "颜色", "value_zh": "红色", "source_locator": "row-b"},
        {"name_zh": "颜色", "value_zh": "红色", "source_locator": "row-a"},
    ]
    reordered = deepcopy(original)
    reordered_product = reordered["product"]
    assert isinstance(reordered_product, dict)
    reordered_product["raw_attributes"].reverse()

    canonical = canonicalize_manifest(original)
    reordered_canonical = canonicalize_manifest(reordered)

    assert canonical.persisted == reordered_canonical.persisted
    assert canonical.semantic_digest == reordered_canonical.semantic_digest


def test_manifest_is_strictly_validated_normalized_and_does_not_mutate_input() -> None:
    original = minimal_manifest()
    before = deepcopy(original)
    canonical = canonicalize_manifest(original)
    assert original == before
    assert canonical.persisted["source"] == {
        "platform": "1688", "product_url": "https://detail.1688.com/offer/123456.html",
        "supplier_product_id": "123456", "captured_at": "2026-07-20T01:00:00Z",
        "collector_version": "collector-1",
    }
    product = canonical.persisted["product"]
    assert isinstance(product, dict)
    assert product["title_zh"] == "Café 商品"
    assets = canonical.persisted["assets"]
    assert isinstance(assets, list)
    assert assets[0]["source_url"] == "https://cdn.example.com/p.jpg"
    assert len(canonical.semantic_digest) == 64


def test_manifest_rejects_duplicate_content_identity_without_echoing_asset_values() -> None:
    manifest = minimal_manifest()
    assets = manifest["assets"]
    assert isinstance(assets, list)
    duplicate = deepcopy(assets[0])
    duplicate.update(
        {
            "client_id": "same-content-different-client",
            "filename": "sensitive-duplicate-name.jpg",
            "source_url": "https://cdn.example.com/sensitive-duplicate.jpg",
        }
    )
    assets.append(duplicate)

    with pytest.raises(CatalogManifestError) as captured:
        canonicalize_manifest(manifest)

    assert captured.value.code is CatalogErrorCode.CONTRACT_INVALID
    assert "sensitive-duplicate-name.jpg" not in str(captured.value)
    assert "https://cdn.example.com/sensitive-duplicate.jpg" not in str(captured.value)
    assert "a" * 64 not in str(captured.value)


def test_manifest_allows_same_content_identity_with_different_content_types() -> None:
    manifest = minimal_manifest()
    assets = manifest["assets"]
    assert isinstance(assets, list)
    png_asset = deepcopy(assets[0])
    png_asset.update(
        {
            "client_id": "same-digest-png",
            "filename": "product.png",
            "content_type": "image/png",
        }
    )
    assets.append(png_asset)

    canonical = canonicalize_manifest(manifest)

    persisted_assets = canonical.persisted["assets"]
    assert isinstance(persisted_assets, list)
    assert {(asset["sha256"], asset["content_type"]) for asset in persisted_assets} == {
        ("a" * 64, "image/jpeg"),
        ("a" * 64, "image/png"),
    }


def test_manifest_allows_a_shared_asset_client_id_across_skus() -> None:
    manifest = minimal_manifest()
    skus = manifest["skus"]
    assert isinstance(skus, list)
    shared_asset_sku = deepcopy(skus[0])
    shared_asset_sku["supplier_sku_id"] = "sku-2"
    shared_asset_sku["supplier_sku_name_zh"] = "蓝色款"
    shared_asset_sku["attributes"] = [{"name_zh": "颜色", "value_zh": "蓝色"}]
    skus.append(shared_asset_sku)

    canonical = canonicalize_manifest(manifest)

    persisted_skus = canonical.persisted["skus"]
    assert isinstance(persisted_skus, list)
    assert [sku["asset_client_ids"] for sku in persisted_skus] == [["img-1"], ["img-1"]]


@pytest.mark.parametrize("extra_key", ["upload_batch_id", "snapshot_id", "source_position"])
def test_contract_external_runtime_metadata_is_rejected(extra_key: str) -> None:
    manifest = minimal_manifest()
    manifest[extra_key] = "018f0000-0000-7000-8000-000000000001"
    with pytest.raises(CatalogManifestError) as captured:
        canonicalize_manifest(manifest)
    assert captured.value.code is CatalogErrorCode.CONTRACT_INVALID


Mutation = Callable[[dict[str, object]], None]


@pytest.mark.parametrize(
    "mutation",
    [lambda value: value.update({"schema_version": "1.0"}),
     lambda value: value.update({"unexpected": True}),
     lambda value: value["assets"][0].update({"content_type": "video/mp4"})],
)
def test_invalid_v11_contract_is_rejected(mutation: Mutation) -> None:
    manifest = minimal_manifest()
    mutation(manifest)
    with pytest.raises(CatalogManifestError) as captured:
        canonicalize_manifest(manifest)
    assert captured.value.code is CatalogErrorCode.CONTRACT_INVALID


def test_sensitive_fields_are_rejected_without_echoing_values() -> None:
    manifest = minimal_manifest()
    manifest["product"]["nested"] = {"Access - Token": "must-not-leak"}
    with pytest.raises(CatalogManifestError) as captured:
        canonicalize_manifest(manifest)
    assert captured.value.code is CatalogErrorCode.CONTRACT_INVALID
    assert "must-not-leak" not in str(captured.value)
