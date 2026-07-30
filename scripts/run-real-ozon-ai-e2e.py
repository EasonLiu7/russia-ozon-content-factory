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
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--email", default="staging-owner@example.invalid")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--origin", default="https://app.yesri.fun")
    arguments = parser.parse_args()

    password = Path("/run/runtime/owner_password").read_text().strip()
    client = ApiClient(arguments.base_url, arguments.origin)
    client.request(
        "POST",
        "/api/v1/auth/login",
        {"email": arguments.email, "password": password},
        expected_status=204,
    )
    principal = client.request("GET", "/api/v1/auth/me")
    organization = next(
        item
        for item in principal["organizations"]
        if item["id"] == principal["default_organization_id"]
    )
    client.set_tenant_context(
        organization_id=organization["id"],
        business_space_id=organization["business_spaces"][0]["id"],
    )

    provider = client.request("GET", "/api/v1/ozon/provider-status")
    require(provider["connected"] is True, "OZON_NOT_CONNECTED")
    require(provider["external_write"] is False, "OZON_WRITE_FLAG_UNSAFE")

    product_id = arguments.product_id
    facts = (
        ("product_name", "Дорожная сумка-органайзер", "travel-organizer-bag"),
        ("material", "Полиэстер", "polyester"),
        ("color", "Чёрный", "black"),
    )
    for index, (fact_key, value, normalized) in enumerate(facts, start=1):
        fact = client.request(
            "POST",
            f"/api/v1/products/{product_id}/facts",
            {
                "fact_key": fact_key,
                "value": value,
                "normalized_value": normalized,
                "unit": None,
                "language": "ru-RU",
                "scope": "PRODUCT",
                "sku_id": None,
                "source_kind": "MANUAL_VERIFIED",
                "source_ref": "P0-S05-REAL-E2E",
                "confidence": 1,
                "high_risk": False,
            },
            idempotency_key=f"p0-s05-real-e2e-fact-{index}",
            expected_status=201,
        )
        if fact["status"] == "PENDING":
            client.request(
                "POST",
                f"/api/v1/products/{product_id}/facts/{fact['id']}/decisions",
                {
                    "action": "CONFIRM",
                    "expected_version": fact["row_version"],
                    "reason": "P0-S05 真实只读与 AI 生图闭环测试",
                },
            )

    fact_package = client.request(
        "POST",
        f"/api/v1/products/{product_id}/fact-packages",
        idempotency_key="p0-s05-real-e2e-fact-package",
        expected_status=201,
    )
    content_draft = client.request(
        "POST",
        f"/api/v1/products/{product_id}/content-drafts",
        {"fact_package_id": fact_package["id"]},
        idempotency_key="p0-s05-real-e2e-content-draft",
        expected_status=201,
    )
    quality = client.request(
        "GET", f"/api/v1/content-drafts/{content_draft['id']}/quality"
    )
    require(quality["passed"] is True, "CONTENT_QUALITY_BLOCKED")
    if content_draft["status"] != "APPROVED":
        content_draft = client.request(
            "POST",
            f"/api/v1/content-drafts/{content_draft['id']}/review",
            {
                "decision": "APPROVE",
                "reason": "P0-S05 端到端测试内容已人工确认",
                "expected_row_version": content_draft["row_version"],
            },
        )
    content_package = client.request(
        "POST",
        f"/api/v1/content-drafts/{content_draft['id']}/packages",
        idempotency_key="p0-s05-real-e2e-content-package",
        expected_status=201,
    )

    target = {
        "content_package_id": content_package["id"],
        "image_package_ids": [],
        "platform": "OZON",
        "store_reference": "ozon-test",
        "category_id": "17028922",
        "type_id": "99383",
        "offer_id": "GX-P0-S05-REAL-E2E",
        "price": "1990.00",
        "currency": "RUB",
    }
    initial_dry_run = client.request(
        "POST",
        f"/api/v1/products/{product_id}/publication-dry-runs",
        target,
        idempotency_key="p0-s05-real-e2e-ozon-before-image",
        expected_status=201,
    )
    require(
        any(
            item["code"] == "OZON_TARGET_READ_VERIFIED"
            for item in initial_dry_run["validations"]
        ),
        "OZON_TARGET_NOT_VERIFIED",
    )
    require(initial_dry_run["external_write"] is False, "OZON_WRITE_FLAG_UNSAFE")

    image_job = client.request(
        "POST",
        f"/api/v1/products/{product_id}/image-generation-jobs",
        {
            "content_package_id": content_package["id"],
            "sku_id": None,
            "image_type": "MAIN",
            "quantity": 1,
            "prompt": (
                "A premium black polyester travel organizer bag centered on a clean "
                "white studio background, realistic ecommerce product photography, "
                "soft shadow, no text, no logo, square composition."
            ),
            "size": "1024x1024",
            "quality": "medium",
            "output_format": "png",
        },
        idempotency_key="p0-s05-real-e2e-image-job",
        expected_status=201,
    )
    if image_job["status"] in {"PLANNED", "QUEUED"}:
        client.request(
            "POST",
            f"/api/v1/image-generation-jobs/{image_job['id']}/start",
            expected_status=202,
        )
    image_job = wait_for_job(client, product_id, image_job["id"])
    require(image_job["status"] == "SUCCEEDED", f"AI_JOB_{image_job['status']}")

    assets = client.request("GET", f"/api/v1/products/{product_id}/image-assets")
    asset = next(
        item for item in assets if item["generation_job_id"] == image_job["id"]
    )
    require(asset["quality_passed"] is True, "AI_IMAGE_QUALITY_BLOCKED")
    if asset["status"] not in {"APPROVED", "FROZEN"}:
        asset = client.request(
            "POST",
            f"/api/v1/image-assets/{asset['id']}/review",
            {
                "decision": "APPROVE",
                "reason": "P0-S05 真实 AI 生图端到端验收",
                "expected_row_version": asset["row_version"],
            },
        )
    image_package = client.request(
        "POST",
        f"/api/v1/image-assets/{asset['id']}/packages",
        idempotency_key="p0-s05-real-e2e-image-package",
        expected_status=201,
    )

    target["image_package_ids"] = [image_package["id"]]
    final_dry_run = client.request(
        "POST",
        f"/api/v1/products/{product_id}/publication-dry-runs",
        target,
        idempotency_key="p0-s05-real-e2e-ozon-ready",
        expected_status=201,
    )
    require(final_dry_run["status"] == "READY", "OZON_DRY_RUN_NOT_READY")
    require(final_dry_run["external_write"] is False, "OZON_WRITE_FLAG_UNSAFE")

    print("REAL_E2E_PASS=true")
    print(f"OZON_SELLER_NAME={provider['seller_name']}")
    print(f"OZON_WAREHOUSE_COUNT={provider['warehouse_count']}")
    print(f"OZON_DRY_RUN_ID={final_dry_run['id']}")
    print(f"OZON_DRY_RUN_STATUS={final_dry_run['status']}")
    print(f"OZON_DRY_RUN_DIGEST={final_dry_run['digest']}")
    print("OZON_EXTERNAL_WRITE=false")
    print(f"AI_JOB_ID={image_job['id']}")
    print(f"AI_MODEL={image_job['provider_model']}")
    print(f"AI_ESTIMATED_COST_MICRO_CNY={image_job['estimated_cost_microunits']}")
    print(f"AI_ASSET_ID={asset['id']}")
    print(f"AI_ASSET_SHA256={asset['sha256_hex']}")
    print(f"AI_ASSET_DIMENSIONS={asset['width_px']}x{asset['height_px']}")
    print(f"AI_IMAGE_PACKAGE_ID={image_package['id']}")


def wait_for_job(
    client: ApiClient, product_id: str, job_id: str
) -> dict[str, Any]:
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        jobs = client.request(
            "GET", f"/api/v1/products/{product_id}/image-generation-jobs"
        )
        job = next(item for item in jobs if item["id"] == job_id)
        if job["status"] in {"SUCCEEDED", "FAILED"}:
            return job
        time.sleep(5)
    raise RuntimeError("AI_JOB_TIMEOUT")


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
        idempotency_key: str | None = None,
        expected_status: int = 200,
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
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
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
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP_{error.code}:{path}:{detail[:500]}") from error
        if status != expected_status:
            raise RuntimeError(f"HTTP_{status}:{path}:EXPECTED_{expected_status}")
        return json.loads(raw) if raw else None


def require(condition: bool, code: str) -> None:
    if not condition:
        raise RuntimeError(code)


if __name__ == "__main__":
    main()
