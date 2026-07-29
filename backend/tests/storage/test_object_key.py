from typing import cast
from uuid import UUID, uuid4

import pytest

from app.modules.storage.types import InvalidUploadDeclaration, original_object_key
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID


def test_object_key_is_content_addressed() -> None:
    assert original_object_key(
        organization_id=INTERNAL_ORGANIZATION_ID,
        supplier_product_id="123456",
        snapshot_id=UUID("11111111-1111-4111-8111-111111111111"),
        sha256="a" * 64,
        content_type="image/jpeg",
    ) == (
        f"organizations/{INTERNAL_ORGANIZATION_ID}/original/1688/"
        "123456/11111111-1111-4111-8111-111111111111/"
        + "a" * 64
        + ".jpg"
    )


@pytest.mark.parametrize("content_type", ["video/mp4", "image/gif"])
def test_object_key_rejects_unsupported_mime(content_type: str) -> None:
    with pytest.raises(InvalidUploadDeclaration):
        original_object_key(
            organization_id=INTERNAL_ORGANIZATION_ID,
            supplier_product_id="123456",
            snapshot_id=uuid4(),
            sha256="b" * 64,
            content_type=content_type,
        )


@pytest.mark.parametrize("supplier_product_id", ["123/456", "..", "123\\456"])
def test_object_key_rejects_path_characters_in_supplier_product_id(supplier_product_id: str) -> None:
    with pytest.raises(InvalidUploadDeclaration):
        original_object_key(
            organization_id=INTERNAL_ORGANIZATION_ID,
            supplier_product_id=supplier_product_id,
            snapshot_id=uuid4(),
            sha256="b" * 64,
            content_type="image/jpeg",
        )


@pytest.mark.parametrize("sha256", ["B" * 64, "b" * 63, "g" * 64])
def test_object_key_rejects_noncanonical_sha256(sha256: str) -> None:
    with pytest.raises(InvalidUploadDeclaration):
        original_object_key(
            organization_id=INTERNAL_ORGANIZATION_ID,
            supplier_product_id="123456",
            snapshot_id=uuid4(),
            sha256=sha256,
            content_type="image/jpeg",
        )


@pytest.mark.parametrize(
    "snapshot_id", ["../../other-object", "11111111-1111-4111-8111-111111111111/.."]
)
def test_object_key_rejects_non_uuid_snapshot_id(snapshot_id: str) -> None:
    with pytest.raises(InvalidUploadDeclaration):
        original_object_key(
            organization_id=INTERNAL_ORGANIZATION_ID,
            supplier_product_id="123456",
            snapshot_id=cast(UUID, snapshot_id),
            sha256="b" * 64,
            content_type="image/jpeg",
        )
