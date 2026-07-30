from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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


@dataclass(frozen=True, slots=True)
class OzonCatalogProduct:
    product_id: str
    offer_id: str
    name: str
    description_category_id: str | None
    type_id: str | None
    visibility: str | None
    archived: bool
    barcodes: tuple[str, ...]
    media_urls: tuple[str, ...]
    moderation_status: str | None
    moderation_message: str | None
    attributes: tuple[dict[str, object], ...]
    payload: dict[str, object]


@dataclass(frozen=True, slots=True)
class OzonCatalogPage:
    items: tuple[OzonCatalogProduct, ...]
    next_cursor: str
    total: int | None


@dataclass(frozen=True, slots=True)
class OzonCommerceSnapshot:
    prices: tuple[dict[str, object], ...]
    stocks: tuple[dict[str, object], ...]
    warehouses: tuple[dict[str, object], ...]
    promotions: tuple[dict[str, object], ...]


@dataclass(frozen=True, slots=True)
class OzonFulfillmentSnapshot:
    fbs_postings: tuple[dict[str, object], ...]
    fbo_postings: tuple[dict[str, object], ...]
    returns: tuple[dict[str, object], ...]


@dataclass(frozen=True, slots=True)
class OzonFinanceSnapshot:
    transactions: tuple[dict[str, object], ...]
    cash_flows: tuple[dict[str, object], ...]
    cash_flow_details: tuple[dict[str, object], ...]


class JsonTransport(Protocol):
    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout_seconds: float,
    ) -> Mapping[str, Any]: ...

    def get_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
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
        return self._send(request=request, timeout_seconds=timeout_seconds)

    def get_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> Mapping[str, Any]:
        request = Request(url=url, headers=headers, method="GET")
        return self._send(request=request, timeout_seconds=timeout_seconds)

    def _send(
        self, *, request: Request, timeout_seconds: float
    ) -> Mapping[str, Any]:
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

    def read_catalog_page(self, *, cursor: str, limit: int = 100) -> OzonCatalogPage:
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        listing = self._post(
            "/v3/product/list",
            {
                "filter": {"visibility": "ALL"},
                "last_id": cursor,
                "limit": limit,
            },
        )
        result = listing.get("result")
        if not isinstance(result, Mapping) or not isinstance(result.get("items"), list):
            raise OzonReadError("OZON_PRODUCT_LIST_RESPONSE_INVALID")
        references = result["items"]
        product_ids = [
            value
            for item in references
            if isinstance(item, Mapping)
            and (value := _integer_identifier(item.get("product_id"))) is not None
        ]
        if not product_ids:
            return OzonCatalogPage(
                items=(),
                next_cursor=_string_value(result.get("last_id")) or "",
                total=_integer_value(result.get("total")),
            )
        details = self._post("/v3/product/info/list", {"product_id": product_ids})
        detail_items = details.get("items")
        if not isinstance(detail_items, list):
            nested_result = details.get("result")
            if isinstance(nested_result, Mapping):
                detail_items = nested_result.get("items")
        attributes = self._post(
            "/v3/products/info/attributes",
            {
                "filter": {"product_id": product_ids, "visibility": "ALL"},
                "limit": min(limit, 1000),
                "sort_dir": "ASC",
            },
        )
        attribute_items = attributes.get("result")
        if not isinstance(detail_items, list) or not isinstance(attribute_items, list):
            raise OzonReadError("OZON_PRODUCT_INFO_RESPONSE_INVALID")
        details_by_id = _index_products(detail_items)
        attributes_by_id = _index_products(attribute_items)
        products = tuple(
            _catalog_product(
                reference,
                details_by_id.get(product_id, {}),
                attributes_by_id.get(product_id, {}),
            )
            for reference in references
            if isinstance(reference, Mapping)
            and (product_id := _string_identifier(reference.get("product_id"))) is not None
        )
        return OzonCatalogPage(
            items=products,
            next_cursor=_string_value(result.get("last_id")) or "",
            total=_integer_value(result.get("total")),
        )

    def read_commerce_snapshot(self) -> OzonCommerceSnapshot:
        prices = self._read_cursor_items(
            "/v5/product/info/prices",
            {"filter": {"visibility": "ALL"}, "cursor": "", "limit": 1000},
            item_key="items",
        )
        stocks = self._read_cursor_items(
            "/v4/product/info/stocks",
            {"filter": {}, "cursor": "", "limit": 1000},
            item_key="items",
        )
        warehouses = self._read_cursor_items(
            "/v2/warehouse/list",
            {"cursor": "", "limit": 100},
            item_key="warehouses",
            has_next_key="has_next",
        )
        promotions_response = self._get("/v1/actions")
        promotions_value = promotions_response.get("result")
        if not isinstance(promotions_value, list):
            raise OzonReadError("OZON_ACTIONS_RESPONSE_INVALID")
        promotions = tuple(
            dict(item) for item in promotions_value if isinstance(item, Mapping)
        )
        return OzonCommerceSnapshot(
            prices=prices,
            stocks=stocks,
            warehouses=warehouses,
            promotions=promotions,
        )

    def read_fulfillment_snapshot(
        self, *, days: int = 30
    ) -> OzonFulfillmentSnapshot:
        if days < 1 or days > 366:
            raise ValueError("days must be between 1 and 366")
        until = datetime.now(UTC)
        since = until - timedelta(days=days)
        date_filter = {
            "since": since.isoformat().replace("+00:00", "Z"),
            "to": until.isoformat().replace("+00:00", "Z"),
        }
        fbs = self._read_offset_postings(
            "/v3/posting/fbs/list",
            {
                "dir": "DESC",
                "filter": date_filter,
                "with": {
                    "analytics_data": True,
                    "barcodes": True,
                    "financial_data": True,
                    "translit": True,
                },
            },
            nested_result=True,
        )
        fbo = self._read_offset_postings(
            "/v2/posting/fbo/list",
            {
                "dir": "DESC",
                "filter": date_filter,
                "translit": True,
                "with": {"analytics_data": True, "financial_data": True},
            },
            nested_result=False,
        )
        returns_response = self._post(
            "/v1/returns/list",
            {"filter": date_filter, "limit": 1000},
        )
        returns_value = returns_response.get("returns")
        if not isinstance(returns_value, list):
            raise OzonReadError("OZON_RETURNS_RESPONSE_INVALID")
        returns = tuple(
            dict(item) for item in returns_value if isinstance(item, Mapping)
        )
        return OzonFulfillmentSnapshot(
            fbs_postings=fbs,
            fbo_postings=fbo,
            returns=returns,
        )

    def read_finance_snapshot(self, *, days: int = 30) -> OzonFinanceSnapshot:
        if days < 1 or days > 366:
            raise ValueError("days must be between 1 and 366")
        until = datetime.now(UTC)
        since = until - timedelta(days=days)
        date_filter = {
            "from": since.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "to": until.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        }
        transactions = self._read_finance_pages(
            "/v3/finance/transaction/list",
            {
                "filter": {
                    "date": date_filter,
                    "operation_type": [],
                    "posting_number": "",
                    "transaction_type": "all",
                }
            },
            item_key="operations",
        )
        cash_flow_response = self._post(
            "/v1/finance/cash-flow-statement/list",
            {"date": date_filter, "page": 1, "page_size": 1000},
        )
        cash_flow_result = cash_flow_response.get("result")
        if not isinstance(cash_flow_result, Mapping):
            raise OzonReadError("OZON_FINANCE_RESPONSE_INVALID")
        cash_flows_value = cash_flow_result.get("cash_flows")
        details_value = cash_flow_result.get("details")
        if not isinstance(cash_flows_value, list) or not isinstance(details_value, list):
            raise OzonReadError("OZON_FINANCE_RESPONSE_INVALID")
        return OzonFinanceSnapshot(
            transactions=transactions,
            cash_flows=tuple(
                dict(item) for item in cash_flows_value if isinstance(item, Mapping)
            ),
            cash_flow_details=tuple(
                dict(item) for item in details_value if isinstance(item, Mapping)
            ),
        )

    def _read_finance_pages(
        self,
        path: str,
        payload: dict[str, object],
        *,
        item_key: str,
    ) -> tuple[dict[str, object], ...]:
        items: list[dict[str, object]] = []
        page = 1
        while True:
            response = self._post(
                path, {**payload, "page": page, "page_size": 1000}
            )
            result = response.get("result")
            if not isinstance(result, Mapping):
                raise OzonReadError("OZON_FINANCE_RESPONSE_INVALID")
            values = result.get(item_key)
            if not isinstance(values, list):
                raise OzonReadError("OZON_FINANCE_RESPONSE_INVALID")
            items.extend(dict(item) for item in values if isinstance(item, Mapping))
            page_count = _integer_value(result.get("page_count")) or 0
            if page >= page_count or not values:
                break
            page += 1
        return tuple(items)

    def _read_offset_postings(
        self,
        path: str,
        payload: dict[str, object],
        *,
        nested_result: bool,
    ) -> tuple[dict[str, object], ...]:
        items: list[dict[str, object]] = []
        offset = 0
        while True:
            response = self._post(
                path, {**payload, "limit": 1000, "offset": offset}
            )
            result = response.get("result")
            if nested_result:
                if not isinstance(result, Mapping):
                    raise OzonReadError("OZON_POSTINGS_RESPONSE_INVALID")
                page = result.get("postings")
                has_next = bool(result.get("has_next"))
            else:
                page = result
                has_next = isinstance(page, list) and len(page) == 1000
            if not isinstance(page, list):
                raise OzonReadError("OZON_POSTINGS_RESPONSE_INVALID")
            normalized = [
                dict(item) for item in page if isinstance(item, Mapping)
            ]
            items.extend(normalized)
            if not has_next or not normalized:
                break
            offset += len(normalized)
        return tuple(items)

    def _read_cursor_items(
        self,
        path: str,
        payload: dict[str, object],
        *,
        item_key: str,
        has_next_key: str | None = None,
    ) -> tuple[dict[str, object], ...]:
        items: list[dict[str, object]] = []
        seen_cursors: set[str] = set()
        current_payload = dict(payload)
        while True:
            response = self._post(path, current_payload)
            page_items = response.get(item_key)
            if not isinstance(page_items, list):
                raise OzonReadError("OZON_COMMERCE_RESPONSE_INVALID")
            items.extend(dict(item) for item in page_items if isinstance(item, Mapping))
            cursor = _string_value(response.get("cursor")) or ""
            has_next = bool(response.get(has_next_key)) if has_next_key else bool(cursor)
            if not has_next or not cursor:
                break
            if cursor in seen_cursors:
                raise OzonReadError("OZON_CURSOR_REPEATED")
            seen_cursors.add(cursor)
            current_payload["cursor"] = cursor
        return tuple(items)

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

    def _get(self, path: str) -> Mapping[str, Any]:
        try:
            return self._transport.get_json(
                url=f"{self._base_url}{path}",
                headers={
                    "Client-Id": self._client_id,
                    "Api-Key": self._api_key,
                    "Content-Type": "application/json",
                },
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


def _catalog_product(
    reference: Mapping[str, Any],
    detail: Mapping[str, Any],
    attributes: Mapping[str, Any],
) -> OzonCatalogProduct:
    product_id = _string_identifier(reference.get("product_id"))
    if product_id is None:
        raise OzonReadError("OZON_PRODUCT_INFO_RESPONSE_INVALID")
    offer_id = _string_value(detail.get("offer_id")) or _string_value(
        reference.get("offer_id")
    )
    if offer_id is None:
        raise OzonReadError("OZON_PRODUCT_INFO_RESPONSE_INVALID")
    statuses = detail.get("statuses")
    status_mapping = statuses if isinstance(statuses, Mapping) else {}
    attribute_values = attributes.get("attributes")
    normalized_attributes = (
        tuple(dict(value) for value in attribute_values if isinstance(value, Mapping))
        if isinstance(attribute_values, list)
        else ()
    )
    payload: dict[str, object] = {
        "reference": dict(reference),
        "detail": dict(detail),
        "attributes": dict(attributes),
    }
    return OzonCatalogProduct(
        product_id=product_id,
        offer_id=offer_id,
        name=_string_value(detail.get("name")) or offer_id,
        description_category_id=_string_identifier(
            detail.get("description_category_id")
            or attributes.get("description_category_id")
        ),
        type_id=_string_identifier(detail.get("type_id") or attributes.get("type_id")),
        visibility=_string_value(detail.get("visibility") or reference.get("visibility")),
        archived=bool(
            detail.get("is_archived", reference.get("is_archived", False))
        ),
        barcodes=_string_tuple(detail.get("barcodes")),
        media_urls=_string_tuple(detail.get("images")),
        moderation_status=_string_value(status_mapping.get("moderate_status")),
        moderation_message=_string_value(status_mapping.get("status_description")),
        attributes=normalized_attributes,
        payload=payload,
    )


def _index_products(values: list[object]) -> dict[str, Mapping[str, Any]]:
    indexed: dict[str, Mapping[str, Any]] = {}
    for value in values:
        if not isinstance(value, Mapping):
            continue
        product_id = _string_identifier(value.get("id") or value.get("product_id"))
        if product_id is not None:
            indexed[product_id] = value
    return indexed


def _integer_identifier(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        normalized = int(value.strip())
        return normalized if normalized > 0 else None
    return None


def _string_identifier(value: object) -> str | None:
    integer = _integer_identifier(value)
    return str(integer) if integer is not None else None


def _integer_value(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _string_value(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(
        normalized
        for item in value
        if (normalized := _string_value(item)) is not None
    )
