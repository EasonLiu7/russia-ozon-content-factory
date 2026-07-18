from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest


ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = ROOT / "docs" / "contracts" / "import-manifest.schema.json"
V10_SCHEMA_PATH = ROOT / "docs" / "contracts" / "import-manifest.v1.0.schema.json"
V10_SCHEMA_SHA256 = "0ca94a46a737fae4e31ff973593d21718f418d79eb0b377a8ad0073d47355d58"


def load_schema(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def valid_manifest() -> dict[str, object]:
    return {
        "schema_version": "1.1",
        "source": {
            "platform": "1688",
            "product_url": "https://detail.1688.com/offer/123456.html",
            "supplier_product_id": "123456",
            "captured_at": "2026-07-19T00:00:00Z",
        },
        "product": {"title_zh": "脱敏测试商品"},
        "skus": [
            {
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
                "byte_size": 1,
            }
        ],
    }


def validation_errors(instance: dict[str, object]) -> list[object]:
    validator = Draft202012Validator(load_schema(SCHEMA_PATH), format_checker=FormatChecker())
    return list(validator.iter_errors(instance))


def test_v10_schema_archive_is_an_unchanged_snapshot() -> None:
    assert sha256(V10_SCHEMA_PATH.read_bytes()).hexdigest() == V10_SCHEMA_SHA256


@pytest.mark.parametrize("content_type", ["image/jpeg", "image/png", "image/webp"])
def test_v11_schema_accepts_each_supported_image_type(content_type: str) -> None:
    manifest = valid_manifest()
    assets = manifest["assets"]
    assert isinstance(assets, list)
    assets[0]["content_type"] = content_type

    assert validation_errors(manifest) == []


def test_v11_schema_rejects_video_mp4_in_assets() -> None:
    manifest = valid_manifest()
    assets = manifest["assets"]
    assert isinstance(assets, list)
    assets[0]["content_type"] = "video/mp4"

    assert validation_errors(manifest)


def test_v11_schema_rejects_video_kind_in_assets() -> None:
    manifest = valid_manifest()
    assets = manifest["assets"]
    assert isinstance(assets, list)
    assets[0]["kind"] = "video"

    assert validation_errors(manifest)


@pytest.mark.parametrize(
    "source_url",
    [
        "https://video.example.com/source.mp4?signature=redacted",
        "https://video.example.com/source.mp4#fragment",
    ],
)
def test_v11_schema_rejects_video_source_urls_with_query_or_fragment(source_url: str) -> None:
    manifest = valid_manifest()
    manifest["video_sources"] = [{"source_url": source_url}]

    assert validation_errors(manifest)


@pytest.mark.parametrize(
    "source_url",
    [
        "http://video.example.com/source.mp4",
        "https//video.example.com/source.mp4",
        "https://not a valid url",
    ],
)
def test_v11_schema_rejects_non_https_or_invalid_video_source_urls(source_url: str) -> None:
    manifest = valid_manifest()
    manifest["video_sources"] = [{"source_url": source_url}]

    assert validation_errors(manifest)


def test_v11_schema_accepts_https_video_source_without_query_or_fragment() -> None:
    manifest = deepcopy(valid_manifest())
    manifest["video_sources"] = [{"source_url": "https://video.example.com/source.mp4"}]

    assert validation_errors(manifest) == []
