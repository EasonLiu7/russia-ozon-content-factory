from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

_DIMENSION_NAMES = frozenset(
    {"尺寸", "产品尺寸", "商品尺寸", "长宽高", "长度", "宽度", "高度", "厚度", "直径"}
)
_UNIT_ALIASES = {
    "毫米": "mm",
    "厘米": "cm",
    "英寸": "in",
    "米": "m",
}
_EXPLICIT_DIMENSION = re.compile(
    r"(?=.*\d)(?=.*(?:mm|cm|m|in))(?:\d+(?:\.\d+)?(?:mm|cm|m|in)?)(?:x\d+(?:\.\d+)?(?:mm|cm|m|in)?)*$"
)


@dataclass(frozen=True, slots=True)
class DimensionEvidence:
    account_id: UUID
    source_product_id: UUID
    sku_id: UUID
    snapshot_id: UUID
    attributes: tuple[tuple[str, str], ...]
    digest: str


def detect_dimension_evidence(
    *,
    account_id: UUID,
    source_product_id: UUID,
    sku_id: UUID,
    snapshot_id: UUID,
    attributes: Sequence[Mapping[str, object]],
) -> DimensionEvidence | None:
    normalized_attributes: list[tuple[str, str]] = []
    for attribute in attributes:
        name = attribute.get("name_zh")
        value = attribute.get("value_zh")
        if not isinstance(name, str) or not isinstance(value, str):
            continue
        normalized_name = _normalize_name(name)
        normalized_value = _normalize_value(value)
        if (
            normalized_name in _DIMENSION_NAMES
            and normalized_value is not None
            and _EXPLICIT_DIMENSION.fullmatch(normalized_value)
        ):
            normalized_attributes.append((normalized_name, normalized_value))
    if not normalized_attributes:
        return None
    canonical_attributes = tuple(sorted(normalized_attributes))
    payload = {
        "account_id": str(account_id),
        "source_product_id": str(source_product_id),
        "sku_id": str(sku_id),
        "snapshot_id": str(snapshot_id),
        "attributes": canonical_attributes,
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return DimensionEvidence(
        account_id, source_product_id, sku_id, snapshot_id, canonical_attributes, hashlib.sha256(encoded).hexdigest()
    )


def evidence_is_current(
    *,
    stored_snapshot_id: UUID,
    stored_digest: str,
    current_snapshot_id: UUID,
    current_evidence: DimensionEvidence | None,
) -> bool:
    return (
        current_evidence is not None
        and stored_snapshot_id == current_snapshot_id
        and current_evidence.snapshot_id == current_snapshot_id
        and stored_digest == current_evidence.digest
    )


def _normalize_name(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).strip().split())


def _normalize_value(value: str) -> str | None:
    normalized = unicodedata.normalize("NFKC", value).lower().strip()
    for source, replacement in _UNIT_ALIASES.items():
        normalized = normalized.replace(source, replacement)
    normalized = normalized.replace("×", "x").replace("*", "x")
    normalized = "".join(normalized.split())
    return normalized or None
