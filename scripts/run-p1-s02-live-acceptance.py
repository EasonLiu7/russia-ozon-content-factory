from __future__ import annotations

import argparse
from http.cookiejar import CookieJar
import json
from pathlib import Path
import time
from typing import Any
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener


def main() -> None:
    parser = argparse.ArgumentParser(
        description="P1-S02 线上业务闭环验收；只写光序内部数据，不调用 Ozon 写接口。"
    )
    parser.add_argument("--source-product-id", required=True)
    parser.add_argument("--snapshot-id", required=True)
    parser.add_argument("--product-id")
    parser.add_argument("--email", default="staging-owner@example.invalid")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--origin", default="https://app.yesri.fun")
    arguments = parser.parse_args()

    client = ApiClient(arguments.base_url, arguments.origin)
    password = Path("/run/runtime/owner_password").read_text().strip()
    client.request(
        "POST",
        "/api/v1/auth/login",
        {"email": arguments.email, "password": password},
        expected_status=204,
    )
    principal = client.request("GET", "/api/v1/auth/me")
    organization = next(
        (
            value
            for value in principal["organizations"]
            if value.get("slug") == "guangxu-internal"
        ),
        next(
            value
            for value in principal["organizations"]
            if value["id"] == principal["default_organization_id"]
        ),
    )
    client.set_tenant_context(
        organization_id=organization["id"],
        business_space_id=next(
            (
                value["id"]
                for value in organization["business_spaces"]
                if value.get("slug") == "ru-ozon"
            ),
            organization["business_spaces"][0]["id"],
        ),
    )

    suffix = str(int(time.time()))
    if arguments.product_id:
        product = client.request(
            "GET",
            f"/api/v1/merchandising/products/{arguments.product_id}",
        )
    else:
        product = client.request(
            "POST",
            "/api/v1/merchandising/products/claim-1688",
            {
                "source_product_id": arguments.source_product_id,
                "snapshot_id": arguments.snapshot_id,
                "product_code": f"GX-1688-LIVE-{suffix}",
                "name": "P1-S02 真实 1688 来源验收商品",
                "brand": "光序验收",
            },
            expected_status=201,
        )
    product_id = product["id"]
    variant_id = product["variants"][0]["id"]
    primary_source = next(value for value in product["sources"] if value["is_primary"])

    if arguments.product_id:
        self_owned_product_id = "already-verified"
    else:
        self_owned = client.request(
            "POST",
            "/api/v1/merchandising/products/self-owned/batch",
            {
                "products": [
                    {
                        "product_code": f"GX-SELF-LIVE-{suffix}",
                        "name": "P1-S02 自有供应链验收商品",
                        "brand": "光序验收",
                        "purchase_price": "12.80",
                        "currency": "CNY",
                        "supplier_name": "光序自有供应链",
                        "weight_g": "420",
                        "variants": [
                            {
                                "sku_code": f"GX-SELF-LIVE-{suffix}-A",
                                "option_values": {"规格": "A"},
                            }
                        ],
                    }
                ]
            },
            expected_status=201,
        )
        require(self_owned["total"] == 1, "SELF_OWNED_BATCH_FAILED")
        self_owned_product_id = self_owned["items"][0]["id"]

    backup = next(
        (value for value in product["sources"] if not value["is_primary"]),
        None,
    )
    if backup is None:
        backup = client.request(
            "POST",
            f"/api/v1/merchandising/products/{product_id}/sources",
            {
                "source_type": "1688",
                "external_id": f"backup-{suffix}",
                "url": "https://detail.1688.com/offer/validation-backup.html",
                "supplier_name": "P1-S02 备用供应商",
                "is_primary": False,
                "purchase_price": "19.20",
                "currency": "CNY",
                "priority": 2,
            },
            expected_status=201,
        )
    require(backup["is_primary"] is False, "BACKUP_SOURCE_FAILED")

    blocked_mapping = client.request(
        "PUT",
        f"/api/v1/merchandising/products/{product_id}/platform-mappings/OZON",
        {
            "category_id": "17028922",
            "type_id": "99383",
            "attributes": {},
            "required_attribute_ids": ["85"],
        },
    )
    require(
        blocked_mapping["readiness"]["ready"] is False,
        "REQUIRED_ATTRIBUTE_GATE_FAILED",
    )

    real_contract = client.request(
        "PUT",
        f"/api/v1/merchandising/products/{product_id}/platform-mappings/OZON",
        {
            "category_id": "17028922",
            "type_id": "99383",
            "attributes": {},
            "validate_with_ozon": True,
            "store_reference": "ozon-test",
        },
    )
    missing = real_contract["readiness"]["missing_required_attribute_ids"]
    mapping = client.request(
        "PUT",
        f"/api/v1/merchandising/products/{product_id}/platform-mappings/OZON",
        {
            "category_id": "17028922",
            "type_id": "99383",
            "attributes": {value: "P1-S02 validation" for value in missing},
            "validate_with_ozon": True,
            "store_reference": "ozon-test",
        },
    )
    require(mapping["readiness"]["ready"] is True, "REAL_OZON_MAPPING_FAILED")
    require(
        mapping["readiness"]["real_validation"]["external_write"] is False,
        "OZON_WRITE_FLAG_UNSAFE",
    )

    low_quote = client.request(
        "POST",
        f"/api/v1/merchandising/variants/{variant_id}/pricing-quotes",
        pricing_payload(sale_price="10"),
        expected_status=201,
    )
    require(low_quote["gate"]["passed"] is False, "LOW_MARGIN_GATE_FAILED")
    profitable_quote = client.request(
        "POST",
        f"/api/v1/merchandising/variants/{variant_id}/pricing-quotes",
        pricing_payload(sale_price="900"),
        expected_status=201,
    )
    require(profitable_quote["gate"]["passed"] is True, "PROFITABLE_GATE_FAILED")

    listing = client.request(
        "POST",
        f"/api/v1/merchandising/products/{product_id}/listing-packages",
        {
            "platform": "OZON",
            "title": "Органайзер для путешествий с несколькими отделениями",
            "description": (
                "Практичный органайзер для аккуратного хранения вещей в поездках."
            ),
            "bullet_points": [
                "Несколько отделений",
                "Подходит для путешествий",
            ],
            "image_urls": ["https://cdn.yesri.fun/p1-s02-validation.png"],
            "content_provider": "AI_ASSISTED",
        },
        expected_status=201,
    )
    require(listing["status"] == "PENDING_REVIEW", "LISTING_NOT_REVIEWABLE")
    package_id = listing["id"]
    approved = client.request(
        "POST",
        f"/api/v1/merchandising/listing-packages/{package_id}/review",
        {"decision": "APPROVE", "reason": "P1-S02 线上人工审核验收"},
    )
    require(approved["status"] == "APPROVED", "LISTING_APPROVAL_FAILED")
    frozen = client.request(
        "POST",
        f"/api/v1/merchandising/listing-packages/{package_id}/freeze",
        {},
    )
    require(frozen["status"] == "FROZEN", "LISTING_FREEZE_FAILED")

    dry_run = client.request(
        "POST",
        f"/api/v1/merchandising/listing-packages/{package_id}/ozon-dry-run",
        {"store_reference": "ozon-test"},
    )
    require(dry_run["status"] == "READY", "OZON_DRY_RUN_NOT_READY")
    require(dry_run["external_write"] is False, "OZON_WRITE_FLAG_UNSAFE")
    require(dry_run["write_endpoint_calls"] == 0, "OZON_WRITE_ENDPOINT_CALLED")
    require(
        all(value["passed"] for value in dry_run["field_results"]),
        "OZON_FIELD_VALIDATION_FAILED",
    )

    client.request(
        "POST",
        f"/api/v1/merchandising/variants/{variant_id}/pricing-quotes",
        pricing_payload(sale_price="950"),
        expected_status=201,
    )
    packages = client.request("GET", "/api/v1/merchandising/listing-packages")
    stale = next(value for value in packages["items"] if value["id"] == package_id)
    require(stale["status"] == "STALE", "UPSTREAM_STALE_PROPAGATION_FAILED")

    conflict = client.request(
        "PATCH",
        f"/api/v1/merchandising/products/{product_id}",
        {"expected_row_version": 999999, "name": "不应覆盖"},
        expected_status=409,
        return_error=True,
    )
    require(conflict["code"] == "ROW_VERSION_CONFLICT", "CONCURRENCY_GATE_FAILED")

    print("P1_S02_LIVE_ACCEPTANCE_PASS=true")
    print(f"PRODUCT_ID={product_id}")
    print(f"SELF_OWNED_PRODUCT_ID={self_owned_product_id}")
    print(f"PRIMARY_SOURCE_ID={primary_source['id']}")
    print(f"BACKUP_SOURCE_ID={backup['id']}")
    print(f"OZON_REQUIRED_ATTRIBUTE_COUNT={len(missing)}")
    print("LOW_MARGIN_BLOCKED=true")
    print("LISTING_REVIEWED_AND_FROZEN=true")
    print("UPSTREAM_CHANGE_MARKED_STALE=true")
    print(f"OZON_DRY_RUN_FIELD_COUNT={len(dry_run['field_results'])}")
    print("OZON_EXTERNAL_WRITE=false")
    print("OZON_WRITE_ENDPOINT_CALLS=0")
    print("CONCURRENCY_CONFLICT_BLOCKED=true")


def pricing_payload(*, sale_price: str) -> dict[str, str]:
    return {
        "platform": "OZON",
        "currency": "RUB",
        "exchange_rate": "12",
        "platform_fee_rate": "0.15",
        "logistics_cost": "90",
        "target_margin_rate": "0.25",
        "minimum_margin_rate": "0.20",
        "sale_price": sale_price,
        "weight_g": "350",
        "domestic_shipping_cost": "3",
        "packaging_cost": "1.5",
        "other_cost": "0",
    }


class ApiClient:
    def __init__(self, base_url: str, origin: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._origin = origin
        self._opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self._organization_id: str | None = None
        self._business_space_id: str | None = None

    def set_tenant_context(
        self, *, organization_id: str, business_space_id: str
    ) -> None:
        self._organization_id = organization_id
        self._business_space_id = business_space_id

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        expected_status: int = 200,
        return_error: bool = False,
    ) -> Any:
        body = (
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
            if payload is not None
            else None
        )
        headers = {"Origin": self._origin}
        if self._organization_id and self._business_space_id:
            headers["X-Organization-ID"] = self._organization_id
            headers["X-Business-Space-ID"] = self._business_space_id
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(
            f"{self._base_url}{path}",
            data=body,
            headers=headers,
            method=method,
        )
        try:
            with self._opener.open(request, timeout=330) as response:
                raw = response.read()
                status = response.status
        except HTTPError as error:
            raw = error.read()
            status = error.code
        decoded = json.loads(raw) if raw else None
        if status != expected_status:
            raise RuntimeError(
                f"{method} {path} expected {expected_status}, got {status}: {decoded}"
            )
        if return_error:
            return decoded
        return decoded


def require(condition: bool, code: str) -> None:
    if not condition:
        raise RuntimeError(code)


if __name__ == "__main__":
    main()
