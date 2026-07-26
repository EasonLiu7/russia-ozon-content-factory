from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import SplitResult, quote, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.modules.audit.service import SENSITIVE_KEYS
from app.modules.catalog.types import CanonicalManifest, CatalogErrorCode


_PRODUCT_URL_PATTERN = re.compile(
    r"^https://detail\.1688\.com/offer/[0-9]+\.html(?:[?#].*)?$"
)
_SUPPLIER_PRODUCT_ID_PATTERN = re.compile(r"^[0-9]{1,32}$")
_CLIENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_PRICE_PATTERN = re.compile(r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?$")
_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")
_FILENAME_PATTERN = re.compile(r"^[^/\\]+$")
_HOST_LABEL_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_INVALID_PERCENT_ESCAPE_PATTERN = re.compile(r"%(?![0-9A-Fa-f]{2})")
_PERCENT_ESCAPE_PATTERN = re.compile(r"%([0-9A-Fa-f]{2})")
_PATH_ASCII_CHARACTERS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~!$&'()*+,;=:@/"
)
_PATH_QUOTE_SAFE = "/-._~!$&'()*+,;=:@%"
_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
_ASSET_KINDS = {
    "product_image",
    "detail_image",
    "instruction_image",
    "sku_image",
    "package_image",
}

NonEmptyText = Annotated[str, Field(min_length=1, max_length=20_000)]


class CatalogManifestError(ValueError):
    """Stable fail-closed error that never echoes untrusted manifest values."""

    def __init__(self, code: CatalogErrorCode = CatalogErrorCode.CONTRACT_INVALID) -> None:
        self.code = code
        super().__init__(code.value)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Attribute(_StrictModel):
    name_zh: str = Field(min_length=1, max_length=200)
    value_zh: str = Field(min_length=1, max_length=2_000)
    source_locator: str | None = Field(default=None, min_length=1, max_length=1_000)


class _Source(_StrictModel):
    platform: Literal["1688"]
    product_url: str = Field(max_length=2_048)
    supplier_product_id: str
    captured_at: str
    collector_version: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("product_url")
    @classmethod
    def validate_product_url(cls, value: str) -> str:
        if not _PRODUCT_URL_PATTERN.fullmatch(value):
            raise ValueError("invalid product URL")
        canonicalize_source_url(value)
        return value

    @field_validator("supplier_product_id")
    @classmethod
    def validate_supplier_product_id(cls, value: str) -> str:
        if not _SUPPLIER_PRODUCT_ID_PATTERN.fullmatch(value):
            raise ValueError("invalid supplier product ID")
        return value

    @field_validator("captured_at")
    @classmethod
    def validate_captured_at(cls, value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("invalid captured timestamp") from error
        if parsed.tzinfo is None:
            raise ValueError("captured timestamp must include timezone")
        return value


class _Product(_StrictModel):
    title_zh: str = Field(min_length=1, max_length=1_000)
    description_zh: NonEmptyText | None = None
    selling_points_zh: list[str] = Field(default_factory=list, max_length=100)
    usage_zh: NonEmptyText | None = None
    category_text_zh: str | None = Field(default=None, min_length=1, max_length=500)
    raw_attributes: list[_Attribute] = Field(default_factory=list, max_length=500)

    @field_validator("selling_points_zh")
    @classmethod
    def validate_selling_points(cls, value: list[str]) -> list[str]:
        if any(not item or len(item) > 2_000 for item in value):
            raise ValueError("invalid selling point")
        return value


class _Sku(_StrictModel):
    supplier_sku_id: str | None = Field(default=None, min_length=1, max_length=200)
    supplier_sku_name_zh: str | None = Field(default=None, min_length=1, max_length=1_000)
    attributes: list[_Attribute] = Field(min_length=1, max_length=50)
    asset_client_ids: list[str] = Field(max_length=200)
    price_cny: str | None = None
    minimum_order_quantity: int | None = Field(default=None, ge=1, le=1_000_000_000)

    @field_validator("asset_client_ids")
    @classmethod
    def validate_asset_client_ids(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)) or any(not _CLIENT_ID_PATTERN.fullmatch(i) for i in value):
            raise ValueError("invalid asset client IDs")
        return value

    @field_validator("price_cny")
    @classmethod
    def validate_price(cls, value: str | None) -> str | None:
        if value is not None and not _PRICE_PATTERN.fullmatch(value):
            raise ValueError("invalid price")
        return value


class _Asset(_StrictModel):
    client_id: str
    kind: str
    filename: str = Field(min_length=1, max_length=255)
    sha256: str
    content_type: str
    byte_size: int = Field(ge=1, le=52_428_800)
    source_url: str | None = Field(default=None, max_length=2_048)
    width_px: int | None = Field(default=None, ge=1, le=50_000)
    height_px: int | None = Field(default=None, ge=1, le=50_000)

    @field_validator("client_id")
    @classmethod
    def validate_client_id(cls, value: str) -> str:
        if not _CLIENT_ID_PATTERN.fullmatch(value):
            raise ValueError("invalid client ID")
        return value

    @field_validator("kind")
    @classmethod
    def validate_kind(cls, value: str) -> str:
        if value not in _ASSET_KINDS:
            raise ValueError("unsupported asset kind")
        return value

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        if not _FILENAME_PATTERN.fullmatch(value):
            raise ValueError("invalid filename")
        return value

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not _SHA256_PATTERN.fullmatch(value):
            raise ValueError("invalid SHA-256")
        return value

    @field_validator("content_type")
    @classmethod
    def validate_content_type(cls, value: str) -> str:
        if value not in _MIME_TYPES:
            raise ValueError("unsupported content type")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        if value is not None:
            canonicalize_source_url(value)
        return value


class _VideoSource(_StrictModel):
    source_url: str = Field(max_length=2_048)

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        canonical = canonicalize_source_url(value)
        if parsed.query or parsed.fragment or canonical != value:
            raise ValueError("video source URL must already be canonical")
        return value


class _Manifest(_StrictModel):
    schema_version: Literal["1.1"]
    source: _Source
    product: _Product
    skus: list[_Sku] = Field(min_length=1, max_length=500)
    assets: list[_Asset] = Field(min_length=1, max_length=2_000)
    video_sources: list[_VideoSource] = Field(default_factory=list, max_length=100)


def _normalized_key(value: str) -> str:
    return re.sub(r"[-_\s]", "", value).casefold()


def _reject_sensitive_keys(value: object) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CatalogManifestError()
            normalized = _normalized_key(key)
            if any(marker in normalized for marker in SENSITIVE_KEYS):
                raise CatalogManifestError()
            _reject_sensitive_keys(item)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for item in value:
            _reject_sensitive_keys(item)


def _text(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value).strip()
    if not normalized:
        raise CatalogManifestError()
    return normalized


def _encoded(value: object) -> bytes:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise CatalogManifestError() from error


def _digest(value: object) -> str:
    return hashlib.sha256(_encoded(value)).hexdigest()


def _canonicalize_url_path(value: str) -> str:
    if _INVALID_PERCENT_ESCAPE_PATTERN.search(value):
        raise ValueError
    for character in _PERCENT_ESCAPE_PATTERN.sub("", value):
        if ord(character) < 128:
            if character not in _PATH_ASCII_CHARACTERS:
                raise ValueError
        elif character.isspace() or unicodedata.category(character).startswith("C"):
            raise ValueError
    normalized = unicodedata.normalize("NFC", value)
    encoded = quote(normalized, safe=_PATH_QUOTE_SAFE)
    return _PERCENT_ESCAPE_PATTERN.sub(lambda match: match.group(0).upper(), encoded)


def canonicalize_source_url(value: str) -> str:
    try:
        if not isinstance(value, str) or not value:
            raise ValueError
        structural_value = value.split("#", 1)[0].split("?", 1)[0]
        if any(
            character.isspace() or unicodedata.category(character).startswith("C")
            for character in structural_value
        ):
            raise ValueError
        parsed = urlsplit(value)
        if parsed.scheme.casefold() != "https" or not parsed.hostname:
            raise ValueError
        if parsed.username is not None or parsed.password is not None:
            raise ValueError
        port = parsed.port
        hostname = parsed.hostname
        if ":" in hostname:
            canonical_hostname = f"[{ipaddress.IPv6Address(hostname).compressed}]"
        else:
            canonical_hostname = hostname.encode("idna").decode("ascii").casefold()
            if len(canonical_hostname) > 253 or any(
                not _HOST_LABEL_PATTERN.fullmatch(label)
                for label in canonical_hostname.split(".")
            ):
                raise ValueError
        netloc = canonical_hostname if port is None else f"{canonical_hostname}:{port}"
        path = _canonicalize_url_path(parsed.path or "/")
        canonical = SplitResult("https", netloc, path, "", "")
        return urlunsplit(canonical)
    except (TypeError, UnicodeError, ValueError) as error:
        raise CatalogManifestError() from error


def canonicalize_attributes(items: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    try:
        attributes = [_Attribute.model_validate(dict(item)) for item in items]
    except (TypeError, ValidationError) as error:
        raise CatalogManifestError() from error
    result: list[dict[str, object]] = []
    for attribute in attributes:
        item: dict[str, object] = {
            "name_zh": _text(attribute.name_zh),
            "value_zh": _text(attribute.value_zh),
        }
        if attribute.source_locator is not None:
            item["source_locator"] = _text(attribute.source_locator)
        result.append(item)
    return sorted(
        result,
        key=lambda item: _encoded(
            (item["name_zh"], item["value_zh"], item.get("source_locator", ""))
        ),
    )


def _semantic_attributes(items: list[dict[str, object]]) -> list[dict[str, object]]:
    return [{"name_zh": item["name_zh"], "value_zh": item["value_zh"]} for item in items]


def sku_attribute_digest(items: Sequence[Mapping[str, object]]) -> str:
    return _digest(_semantic_attributes(canonicalize_attributes(items)))


def _canonical_product(product: _Product) -> dict[str, object]:
    result: dict[str, object] = {"title_zh": _text(product.title_zh)}
    for field_name in ("description_zh", "usage_zh", "category_text_zh"):
        value = getattr(product, field_name)
        if value is not None:
            result[field_name] = _text(value)
    if product.selling_points_zh:
        result["selling_points_zh"] = [_text(item) for item in product.selling_points_zh]
    if product.raw_attributes:
        result["raw_attributes"] = canonicalize_attributes(
            [item.model_dump(exclude_none=True) for item in product.raw_attributes]
        )
    return result


def _canonical_sku(sku: _Sku) -> dict[str, object]:
    result: dict[str, object] = {
        "attributes": canonicalize_attributes(
            [item.model_dump(exclude_none=True) for item in sku.attributes]
        ),
        "asset_client_ids": sorted(sku.asset_client_ids),
    }
    if sku.supplier_sku_id is not None:
        result["supplier_sku_id"] = _text(sku.supplier_sku_id)
    if sku.supplier_sku_name_zh is not None:
        result["supplier_sku_name_zh"] = _text(sku.supplier_sku_name_zh)
    if sku.price_cny is not None:
        result["price_cny"] = sku.price_cny
    if sku.minimum_order_quantity is not None:
        result["minimum_order_quantity"] = sku.minimum_order_quantity
    return result


def _canonical_asset(asset: _Asset) -> dict[str, object]:
    result: dict[str, object] = {
        "client_id": asset.client_id,
        "kind": asset.kind,
        "filename": unicodedata.normalize("NFC", asset.filename),
        "sha256": asset.sha256,
        "content_type": asset.content_type,
        "byte_size": asset.byte_size,
    }
    if asset.source_url is not None:
        result["source_url"] = canonicalize_source_url(asset.source_url)
    if asset.width_px is not None:
        result["width_px"] = asset.width_px
    if asset.height_px is not None:
        result["height_px"] = asset.height_px
    return result


def _sku_sort_key(sku: dict[str, object]) -> tuple[str, str, bytes]:
    supplier_id = sku.get("supplier_sku_id")
    attributes = sku["attributes"]
    assert isinstance(attributes, list)
    return (
        "0" if isinstance(supplier_id, str) else "1",
        supplier_id if isinstance(supplier_id, str) else _digest(_semantic_attributes(attributes)),
        _encoded(sku),
    )


def _asset_sort_key(asset: dict[str, object]) -> tuple[object, ...]:
    width_key = (0, 0) if asset.get("width_px") is None else (1, asset["width_px"])
    height_key = (0, 0) if asset.get("height_px") is None else (1, asset["height_px"])
    return (
        asset["sha256"], asset["kind"], asset["content_type"], asset["byte_size"],
        width_key, height_key, _encoded(asset),
    )


def _semantic_projection(
    persisted: dict[str, object], *, include_ambiguous_content_identities: bool
) -> dict[str, object]:
    source = persisted["source"]
    product = persisted["product"]
    skus = persisted["skus"]
    assets = persisted["assets"]
    videos = persisted.get("video_sources", [])
    assert isinstance(source, dict) and isinstance(product, dict)
    assert isinstance(skus, list) and isinstance(assets, list) and isinstance(videos, list)

    asset_content_identity_by_client = {
        asset["client_id"]: (asset["sha256"], asset["content_type"])
        for asset in assets
    }
    content_types_by_sha: dict[str, set[str]] = {}
    for sha256, content_type in asset_content_identity_by_client.values():
        content_types_by_sha.setdefault(sha256, set()).add(content_type)
    ambiguous_shas = {
        sha256 for sha256, content_types in content_types_by_sha.items()
        if len(content_types) > 1
    }
    semantic_assets = [
        {key: value for key, value in asset.items()
         if key in {"kind", "sha256", "content_type", "byte_size", "width_px", "height_px"}}
        for asset in assets
    ]
    semantic_skus: list[dict[str, object]] = []
    for sku in skus:
        attributes = sku["attributes"]
        client_ids = sku["asset_client_ids"]
        assert isinstance(attributes, list) and isinstance(client_ids, list)
        item = {key: value for key, value in sku.items()
                if key not in {"attributes", "asset_client_ids"}}
        item["attributes"] = _semantic_attributes(attributes)
        try:
            asset_identities = [
                asset_content_identity_by_client[client_id] for client_id in client_ids
            ]
        except KeyError as error:
            raise CatalogManifestError() from error
        item["asset_sha256s"] = sorted(sha256 for sha256, _ in asset_identities)
        if include_ambiguous_content_identities:
            ambiguous_identities = [
                (sha256, content_type)
                for sha256, content_type in asset_identities
                if sha256 in ambiguous_shas
            ]
            if ambiguous_identities:
                item["asset_content_identities"] = [
                    {"sha256": sha256, "content_type": content_type}
                    for sha256, content_type in sorted(ambiguous_identities)
                ]
        semantic_skus.append(item)

    semantic_product = dict(product)
    raw_attributes = semantic_product.get("raw_attributes")
    if isinstance(raw_attributes, list):
        semantic_product["raw_attributes"] = _semantic_attributes(raw_attributes)
    projection: dict[str, object] = {
        "schema_version": persisted["schema_version"],
        "source": {key: source[key] for key in
                   ("platform", "product_url", "supplier_product_id")},
        "product": semantic_product,
        "skus": sorted(semantic_skus, key=_sku_sort_key),
        "assets": sorted(semantic_assets, key=_asset_sort_key),
    }
    if videos:
        projection["video_sources"] = sorted(videos, key=_encoded)
    return projection


def canonicalize_manifest(value: Mapping[str, object]) -> CanonicalManifest:
    _reject_sensitive_keys(value)
    try:
        manifest = _Manifest.model_validate(dict(value))
    except (TypeError, ValidationError) as error:
        raise CatalogManifestError() from error

    source: dict[str, object] = {
        "platform": manifest.source.platform,
        "product_url": canonicalize_source_url(manifest.source.product_url),
        "supplier_product_id": manifest.source.supplier_product_id,
        "captured_at": manifest.source.captured_at,
    }
    if manifest.source.collector_version is not None:
        source["collector_version"] = _text(manifest.source.collector_version)
    assets = [_canonical_asset(asset) for asset in manifest.assets]
    if len({asset["client_id"] for asset in assets}) != len(assets):
        raise CatalogManifestError()
    if len({(asset["sha256"], asset["content_type"]) for asset in assets}) != len(assets):
        raise CatalogManifestError()
    persisted: dict[str, object] = {
        "schema_version": manifest.schema_version,
        "source": source,
        "product": _canonical_product(manifest.product),
        "skus": sorted((_canonical_sku(sku) for sku in manifest.skus), key=_sku_sort_key),
        "assets": sorted(assets, key=_asset_sort_key),
    }
    if manifest.video_sources:
        persisted["video_sources"] = sorted(
            ({"source_url": canonicalize_source_url(item.source_url)}
             for item in manifest.video_sources),
            key=_encoded,
        )
    projection = _semantic_projection(
        persisted, include_ambiguous_content_identities=True
    )
    legacy_projection = _semantic_projection(
        persisted, include_ambiguous_content_identities=False
    )
    return CanonicalManifest(
        persisted=persisted,
        semantic_projection=projection,
        semantic_digest=_digest(projection),
        legacy_semantic_digest=_digest(legacy_projection),
        has_ambiguous_asset_content_identity=projection != legacy_projection,
    )


def semantic_manifest_digest(value: Mapping[str, object]) -> str:
    return canonicalize_manifest(value).semantic_digest
