from copy import deepcopy
from typing import Callable

import pytest

from app.modules.catalog.canonicalization import (
    _asset_sort_key,
    canonicalize_manifest,
    semantic_manifest_digest,
)


def manifest_fixture(*, captured_at: str = "2026-07-20T01:00:00Z",
                     reverse_arrays: bool = False,
                     kind: str = "product_image") -> dict[str, object]:
    assets = [
        {"client_id": "img-red", "kind": kind, "filename": "red-original.jpg",
         "sha256": "a" * 64, "content_type": "image/jpeg", "byte_size": 101,
         "source_url": "https://cdn.example.com/red.jpg?signature=one#preview",
         "width_px": 800, "height_px": 900},
        {"client_id": "img-blue", "kind": "sku_image", "filename": "blue-original.png",
         "sha256": "b" * 64, "content_type": "image/png", "byte_size": 202,
         "source_url": "https://cdn.example.com/blue.png?signature=two",
         "width_px": 700, "height_px": 600},
    ]
    skus = [
        {"supplier_sku_id": "sku-red", "supplier_sku_name_zh": "红色",
         "attributes": [
             {"name_zh": "尺寸", "value_zh": "大", "source_locator": "row-1-col-2"},
             {"name_zh": "颜色", "value_zh": "红色", "source_locator": "row-1-col-1"}],
         "asset_client_ids": ["img-red", "img-blue"], "price_cny": "12.30",
         "minimum_order_quantity": 2},
        {"supplier_sku_id": "sku-blue", "supplier_sku_name_zh": "蓝色",
         "attributes": [{"name_zh": "颜色", "value_zh": "蓝色"}],
         "asset_client_ids": ["img-blue"], "price_cny": "13.40",
         "minimum_order_quantity": 3},
    ]
    if reverse_arrays:
        assets.reverse()
        skus.reverse()
        for sku in skus:
            sku["attributes"] = list(reversed(sku["attributes"]))
            sku["asset_client_ids"] = list(reversed(sku["asset_client_ids"]))
    return {
        "schema_version": "1.1",
        "source": {"platform": "1688",
                   "product_url": "https://detail.1688.com/offer/123456.html?trace=runtime#fragment",
                   "supplier_product_id": "123456", "captured_at": captured_at,
                   "collector_version": "collector-a" if not reverse_arrays else "collector-b"},
        "product": {"title_zh": "测试商品", "description_zh": "商品描述",
                    "selling_points_zh": ["卖点一", "卖点二"], "usage_zh": "使用方式",
                    "category_text_zh": "家居用品",
                    "raw_attributes": [
                        {"name_zh": "材质", "value_zh": "棉", "source_locator": "row-a"},
                        {"name_zh": "产地", "value_zh": "中国", "source_locator": "row-b"}]},
        "skus": skus, "assets": assets,
        "video_sources": [{"source_url": "https://video.example.com/demo.mp4"}],
    }


def test_runtime_metadata_and_array_order_do_not_change_digest() -> None:
    left = manifest_fixture(captured_at="2026-07-20T01:00:00Z", reverse_arrays=False)
    right = manifest_fixture(captured_at="2026-07-21T02:00:00Z", reverse_arrays=True)
    right["source"]["product_url"] = "https://detail.1688.com/offer/123456.html?other=runtime#x"
    right["product"]["raw_attributes"][0]["source_locator"] = "changed-location"
    for index, asset in enumerate(right["assets"]):
        old_id = asset["client_id"]
        new_id = f"runtime-{index}"
        asset["client_id"] = new_id
        asset["filename"] = f"runtime-{index}.jpg"
        for sku in right["skus"]:
            sku["asset_client_ids"] = [new_id if item == old_id else item
                                       for item in sku["asset_client_ids"]]
    assert semantic_manifest_digest(left) == semantic_manifest_digest(right)


def test_asset_kind_change_changes_digest() -> None:
    assert semantic_manifest_digest(manifest_fixture(kind="product_image")) != (
        semantic_manifest_digest(manifest_fixture(kind="sku_image"))
    )


def test_semantic_digest_has_a_fixed_cross_runtime_vector() -> None:
    assert semantic_manifest_digest(manifest_fixture()) == (
        "42220dea64e496a89894c6a43de801904dff3dac1a8f67661f483c541870902a"
    )


Mutation = Callable[[dict[str, object]], None]


def _set_product(field: str, value: object) -> Mutation:
    return lambda manifest: manifest["product"].__setitem__(field, value)


def _set_first_sku(field: str, value: object) -> Mutation:
    return lambda manifest: manifest["skus"][0].__setitem__(field, value)


def _set_first_asset(field: str, value: object) -> Mutation:
    return lambda manifest: manifest["assets"][0].__setitem__(field, value)


@pytest.mark.parametrize(
    "mutation",
    [_set_product("title_zh", "新标题"), _set_product("description_zh", "新描述"),
     _set_product("selling_points_zh", ["新卖点"]), _set_product("usage_zh", "新用法"),
     _set_product("category_text_zh", "新类目"),
     _set_product("raw_attributes", [{"name_zh": "材质", "value_zh": "木"}]),
     _set_first_sku("supplier_sku_id", "sku-red-new"),
     _set_first_sku("supplier_sku_name_zh", "红色新名称"),
     _set_first_sku("attributes", [{"name_zh": "颜色", "value_zh": "酒红"}]),
     _set_first_sku("price_cny", "99.90"), _set_first_sku("minimum_order_quantity", 99),
     _set_first_asset("sha256", "c" * 64), _set_first_asset("content_type", "image/webp"),
     _set_first_asset("byte_size", 303), _set_first_asset("width_px", 801),
     _set_first_asset("height_px", 901), _set_first_asset("kind", "detail_image"),
     lambda manifest: manifest.__setitem__(
         "video_sources", [{"source_url": "https://video.example.com/other.mp4"}])],
)
def test_semantic_business_field_change_changes_digest(mutation: Mutation) -> None:
    baseline = manifest_fixture()
    changed = deepcopy(baseline)
    mutation(changed)
    assert semantic_manifest_digest(baseline) != semantic_manifest_digest(changed)


def test_explicit_sku_asset_mapping_change_changes_digest() -> None:
    baseline = manifest_fixture()
    changed = deepcopy(baseline)
    changed["skus"][0]["asset_client_ids"] = ["img-red"]
    assert semantic_manifest_digest(baseline) != semantic_manifest_digest(changed)


def test_unambiguous_asset_references_keep_the_legacy_semantic_digest() -> None:
    canonical = canonicalize_manifest(manifest_fixture())

    assert canonical.semantic_digest == canonical.legacy_semantic_digest
    red_sku = next(
        item for item in canonical.semantic_projection["skus"]
        if item["supplier_sku_id"] == "sku-red"
    )
    assert red_sku["asset_sha256s"] == ["a" * 64, "b" * 64]


def test_ambiguous_sku_mapping_content_type_change_changes_current_digest() -> None:
    baseline = manifest_fixture()
    assets = baseline["assets"]
    assert isinstance(assets, list)
    first_asset, second_asset = assets
    second_asset["sha256"] = first_asset["sha256"]
    skus = baseline["skus"]
    assert isinstance(skus, list)
    skus[0]["asset_client_ids"] = ["img-red"]
    changed = deepcopy(baseline)
    changed["skus"][0]["asset_client_ids"] = ["img-blue"]

    baseline_canonical = canonicalize_manifest(baseline)
    changed_canonical = canonicalize_manifest(changed)

    assert baseline_canonical.legacy_semantic_digest == changed_canonical.legacy_semantic_digest
    assert baseline_canonical.semantic_digest != changed_canonical.semantic_digest
    red_sku = next(
        item for item in baseline_canonical.semantic_projection["skus"]
        if item["supplier_sku_id"] == "sku-red"
    )
    assert red_sku["asset_content_identities"] == [
        {"sha256": "a" * 64, "content_type": "image/jpeg"}
    ]


def test_optional_asset_dimensions_have_a_total_deterministic_sort_order() -> None:
    base_asset = {
        "client_id": "single-test-only-asset",
        "kind": "product_image",
        "filename": "image.jpg",
        "sha256": "a" * 64,
        "content_type": "image/jpeg",
        "byte_size": 1,
    }
    without_dimensions = dict(base_asset)
    with_dimensions = {**base_asset, "width_px": 100, "height_px": 100}

    assert _asset_sort_key(without_dimensions) < _asset_sort_key(with_dimensions)
