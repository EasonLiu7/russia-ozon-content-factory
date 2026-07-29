from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True, slots=True)
class ImagePriceQuote:
    unit_price_microunits: int
    quantity: int
    total_price_microunits: int
    currency: str
    price_version: str


def quote_image_request(
    *,
    profile: str,
    request_price_cny: Decimal,
    quantity: int,
    price_version: str,
) -> ImagePriceQuote:
    if profile not in {"gpt-image-2-official-key", "gpt-image-2-native"}:
        raise ValueError("unsupported image provider profile")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if request_price_cny <= 0:
        raise ValueError("price must be positive")
    normalized_version = price_version.strip()
    if not normalized_version:
        raise ValueError("price version is required")
    unit_price = int(
        (request_price_cny * Decimal(1_000_000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    return ImagePriceQuote(
        unit_price_microunits=unit_price,
        quantity=quantity,
        total_price_microunits=unit_price * quantity,
        currency="CNY",
        price_version=normalized_version,
    )
