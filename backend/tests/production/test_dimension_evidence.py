from __future__ import annotations

from uuid import UUID

import pytest

from app.modules.production.evidence import detect_dimension_evidence

ACCOUNT_ID = UUID("00000000-0000-0000-0000-000000000001")
PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000002")
SKU_ID = UUID("00000000-0000-0000-0000-000000000003")
SNAPSHOT_ID = UUID("00000000-0000-0000-0000-000000000004")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("尺寸", "10×20×30 cm"),
        ("产品尺寸", "100毫米"),
        ("长宽高", "1.2m x 30cm x 20cm"),
        ("高度", "12 英寸"),
    ],
)
def test_detects_explicit_dimension_evidence(name: str, value: str) -> None:
    evidence = detect_dimension_evidence(
        account_id=ACCOUNT_ID,
        source_product_id=PRODUCT_ID,
        sku_id=SKU_ID,
        snapshot_id=SNAPSHOT_ID,
        attributes=[{"name_zh": name, "value_zh": value}],
    )
    assert evidence is not None
    assert len(evidence.digest) == 64


@pytest.mark.parametrize(
    "attributes",
    [
        [{"name_zh": "规格", "value_zh": "大号"}],
        [{"name_zh": "型号", "value_zh": "L"}],
        [{"name_zh": "尺寸", "value_zh": "100"}],
        [{"name_zh": "图片尺寸", "value_zh": "1000 px"}],
        [{"name_zh": "尺寸", "value_zh": ""}],
        [{"name_zh": "尺寸", "value_zh": True}],
        [{"name_zh": "尺寸"}],
        [{"name_zh": "尺寸", "value_zh": ["10cm"]}],
    ],
)
def test_rejects_non_explicit_or_malformed_dimension_attributes(
    attributes: list[dict[str, object]],
) -> None:
    assert (
        detect_dimension_evidence(
            account_id=ACCOUNT_ID,
            source_product_id=PRODUCT_ID,
            sku_id=SKU_ID,
            snapshot_id=SNAPSHOT_ID,
            attributes=attributes,
        )
        is None
    )
