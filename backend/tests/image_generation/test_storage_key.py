from uuid import UUID

import pytest

from app.modules.image_generation.storage_key import (
    InvalidGeneratedImageKey,
    generated_image_object_key,
)


def test_generated_image_key_is_organization_scoped_and_content_addressed() -> None:
    assert generated_image_object_key(
        organization_id=UUID("10000000-0000-0000-0000-000000000001"),
        job_id=UUID("20000000-0000-0000-0000-000000000002"),
        sha256_hex="a" * 64,
        output_format="png",
    ) == (
        "organizations/10000000-0000-0000-0000-000000000001/generated/images/"
        "20000000-0000-0000-0000-000000000002/"
        f"{'a' * 64}.png"
    )


@pytest.mark.parametrize(
    ("digest", "output_format"),
    [
        ("A" * 64, "png"),
        ("a" * 63, "png"),
        ("a" * 64, "jpg"),
        ("a" * 64, "../png"),
    ],
)
def test_generated_image_key_rejects_untrusted_segments(
    digest: str, output_format: str
) -> None:
    with pytest.raises(InvalidGeneratedImageKey):
        generated_image_object_key(
            organization_id=UUID("10000000-0000-0000-0000-000000000001"),
            job_id=UUID("20000000-0000-0000-0000-000000000002"),
            sha256_hex=digest,
            output_format=output_format,
        )
