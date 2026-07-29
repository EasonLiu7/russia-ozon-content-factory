from decimal import Decimal

import pytest

from app.modules.image_generation.pricing import (
    ImagePriceQuote,
    quote_image_request,
)


def test_official_key_profile_uses_the_user_selected_reference_price() -> None:
    quote = quote_image_request(
        profile="gpt-image-2-official-key",
        request_price_cny=Decimal("0.30"),
        quantity=4,
        price_version="marketplace-reference-2026-07",
    )

    assert quote == ImagePriceQuote(
        unit_price_microunits=300_000,
        quantity=4,
        total_price_microunits=1_200_000,
        currency="CNY",
        price_version="marketplace-reference-2026-07",
    )


def test_quote_rejects_nonpositive_quantity_or_price() -> None:
    with pytest.raises(ValueError, match="quantity"):
        quote_image_request(
            profile="gpt-image-2-official-key",
            request_price_cny=Decimal("0.30"),
            quantity=0,
            price_version="v1",
        )
    with pytest.raises(ValueError, match="price"):
        quote_image_request(
            profile="gpt-image-2-official-key",
            request_price_cny=Decimal("0"),
            quantity=1,
            price_version="v1",
        )


def test_quote_requires_a_versioned_price_snapshot() -> None:
    with pytest.raises(ValueError, match="version"):
        quote_image_request(
            profile="gpt-image-2-native",
            request_price_cny=Decimal("0.07"),
            quantity=1,
            price_version=" ",
        )
