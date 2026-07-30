from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import time
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OzonReadError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class OzonTargetSnapshot:
    store_reference: str
    seller_id: str | None
    seller_name: str
    warehouse_count: int
    description_category_id: str | None = None
    type_id: str | None = None
    category_name: str | None = None


class JsonTransport(Protocol):
    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout_seconds: float,
    ) -> Mapping[str, Any]: ...


class UrllibJsonTransport:
    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout_seconds: float,
    ) -> Mapping[str, Any]:
        body = (
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if payload is not None
            else None
        )
        request = Request(url=url, data=body, headers=headers, method="POST")
        decoded: object | None = None
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                    decoded = json.loads(response.read().decode("utf-8"))
                break
            except HTTPError as error:
                last_error = error
                if error.code < 500:
                    raise OzonReadError("OZON_READ_UNAVAILABLE") from error
            except (URLError, TimeoutError, OSError) as error:
                last_error = error
            except ValueError as error:
                raise OzonReadError("OZON_RESPONSE_INVALID") from error
            if attempt < 2:
                time.sleep(1 << attempt)
        if decoded is None:
            raise OzonReadError("OZON_READ_UNAVAILABLE") from last_error
        if not isinstance(decoded, dict):
            raise OzonReadError("OZON_RESPONSE_INVALID")
        return decoded


class OzonReadOnlyClient:
    """The adapter intentionally exposes only safe Seller API read operations."""

    def __init__(
        self,
        *,
        base_url: str,
        client_id: str,
        api_key: str,
        store_reference: str,
        timeout_seconds: float = 30,
        transport: JsonTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client_id = client_id
        self._api_key = api_key
        self._store_reference = store_reference
        self._timeout_seconds = timeout_seconds
        self._transport = transport or UrllibJsonTransport()

    def connection_snapshot(self) -> OzonTargetSnapshot:
        seller = self._post("/v1/seller/info", {})
        warehouses = self._post("/v2/warehouse/list", {"limit": 50})
        seller_id = seller.get("seller_id")
        company = seller.get("company")
        if isinstance(company, Mapping):
            seller_name = company.get("name")
        else:
            seller_name = company
        normalized_seller_id = (
            str(seller_id).strip()
            if isinstance(seller_id, (str, int)) and str(seller_id).strip()
            else None
        )
        if not isinstance(seller_name, str) or not seller_name.strip():
            seller_name = str(seller.get("name", "")).strip() or "Ozon Seller"
        warehouse_items = warehouses.get("warehouses")
        if not isinstance(warehouse_items, list):
            raise OzonReadError("OZON_WAREHOUSE_RESPONSE_INVALID")
        return OzonTargetSnapshot(
            store_reference=self._store_reference,
            seller_id=normalized_seller_id,
            seller_name=seller_name.strip(),
            warehouse_count=len(warehouse_items),
        )

    def validate_target(
        self,
        *,
        store_reference: str,
        description_category_id: str,
        type_id: str,
    ) -> OzonTargetSnapshot:
        if store_reference.strip() != self._store_reference:
            raise OzonReadError("OZON_STORE_REFERENCE_UNKNOWN")
        target_category_id = description_category_id.strip()
        target_type_id = type_id.strip()
        connection = self.connection_snapshot()
        tree = self._post("/v1/description-category/tree", {"language": "DEFAULT"})
        category = _find_category(tree, target_category_id)
        if category is None:
            raise OzonReadError("OZON_DESCRIPTION_CATEGORY_NOT_FOUND")
        category_name = category.get("category_name")
        if not isinstance(category_name, str) or not category_name.strip():
            raise OzonReadError("OZON_DESCRIPTION_CATEGORY_INVALID")
        product_type = _find_type(category, target_type_id)
        if product_type is None:
            raise OzonReadError("OZON_PRODUCT_TYPE_NOT_FOUND")
        return OzonTargetSnapshot(
            store_reference=connection.store_reference,
            seller_id=connection.seller_id,
            seller_name=connection.seller_name,
            warehouse_count=connection.warehouse_count,
            description_category_id=target_category_id,
            type_id=target_type_id,
            category_name=category_name.strip(),
        )

    def _post(
        self, path: str, payload: dict[str, object] | None
    ) -> Mapping[str, Any]:
        try:
            return self._transport.post_json(
                url=f"{self._base_url}{path}",
                headers={
                    "Client-Id": self._client_id,
                    "Api-Key": self._api_key,
                    "Content-Type": "application/json",
                },
                payload=payload,
                timeout_seconds=self._timeout_seconds,
            )
        except OzonReadError:
            raise
        except Exception as error:
            raise OzonReadError("OZON_READ_UNAVAILABLE") from error


def _find_category(value: object, category_id: str) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        current_id = value.get("description_category_id")
        if isinstance(current_id, (str, int)) and str(current_id) == category_id:
            return value
        for child in value.values():
            match = _find_category(child, category_id)
            if match is not None:
                return match
    elif isinstance(value, list):
        for child in value:
            match = _find_category(child, category_id)
            if match is not None:
                return match
    return None


def _find_type(value: object, type_id: str) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        current_id = value.get("type_id")
        if isinstance(current_id, (str, int)) and str(current_id) == type_id:
            return value
        for child in value.values():
            match = _find_type(child, type_id)
            if match is not None:
                return match
    elif isinstance(value, list):
        for child in value:
            match = _find_type(child, type_id)
            if match is not None:
                return match
    return None
