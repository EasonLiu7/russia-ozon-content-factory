from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any
from urllib.error import URLError

import pytest

from app.modules.publication import ozon_provider
from app.modules.publication.ozon_provider import (
    OzonReadError,
    OzonReadOnlyClient,
    UrllibJsonTransport,
)


class RecordingTransport:
    def __init__(self, responses: dict[str, Mapping[str, Any] | Exception]) -> None:
        self.responses = responses
        self.calls: list[
            tuple[str, dict[str, str], dict[str, object] | None, float]
        ] = []

    def post_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object] | None,
        timeout_seconds: float,
    ) -> Mapping[str, Any]:
        self.calls.append((url, headers, payload, timeout_seconds))
        response = self.responses[url]
        if isinstance(response, Exception):
            raise response
        return response

    def get_json(
        self,
        *,
        url: str,
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> Mapping[str, Any]:
        self.calls.append((url, headers, None, timeout_seconds))
        response = self.responses[url]
        if isinstance(response, Exception):
            raise response
        return response


def test_client_reads_seller_warehouses_and_category_without_exposing_credentials() -> None:
    base_url = "https://api-seller.ozon.ru"
    transport = RecordingTransport(
        {
            f"{base_url}/v1/seller/info": {
                "company": {"name": "Test Seller"},
                "seller_id": 1234567,
            },
            f"{base_url}/v2/warehouse/list": {
                "warehouses": [
                    {"warehouse_id": 101, "name": "Moscow", "status": "ACTIVE"}
                ],
                "has_next": False,
                "cursor": "next-page",
            },
            f"{base_url}/v1/description-category/tree": {
                "result": [
                    {
                        "description_category_id": 1,
                        "category_name": "Root",
                        "children": [
                            {
                                "description_category_id": 17028922,
                                "category_name": "Organizers",
                                "children": [
                                    {
                                        "type_id": 17028923,
                                        "type_name": "Storage organizer",
                                        "children": [],
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
        }
    )
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        timeout_seconds=15,
        transport=transport,
    )

    snapshot = client.validate_target(
        store_reference="ozon-test",
        description_category_id="17028922",
        type_id="17028923",
    )

    assert snapshot.seller_id == "1234567"
    assert snapshot.seller_name == "Test Seller"
    assert snapshot.warehouse_count == 1
    assert snapshot.description_category_id == "17028922"
    assert snapshot.type_id == "17028923"
    assert snapshot.category_name == "Organizers"
    assert all(call[1]["Client-Id"] == "secret-client" for call in transport.calls)
    assert all(call[1]["Api-Key"] == "secret-key" for call in transport.calls)
    warehouse_call = next(
        call for call in transport.calls if call[0].endswith("/v2/warehouse/list")
    )
    assert warehouse_call[2] == {"limit": 50}
    assert "secret-key" not in repr(snapshot)
    assert "secret-client" not in repr(snapshot)


def test_client_rejects_unknown_store_reference_before_external_call() -> None:
    transport = RecordingTransport({})
    client = OzonReadOnlyClient(
        base_url="https://api-seller.ozon.ru",
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=transport,
    )

    with pytest.raises(OzonReadError) as error:
        client.validate_target(
            store_reference="other-store",
            description_category_id="17028922",
            type_id="17028923",
        )

    assert error.value.code == "OZON_STORE_REFERENCE_UNKNOWN"
    assert transport.calls == []


def test_client_reads_required_category_attributes_without_write_call() -> None:
    base_url = "https://api-seller.ozon.ru"
    transport = RecordingTransport(
        {
            f"{base_url}/v1/description-category/attribute": {
                "result": [
                    {"id": 85, "name": "Brand", "is_required": True},
                    {"id": 4191, "name": "Product type", "is_required": True},
                    {"id": 10096, "name": "Color", "is_required": False},
                ]
            }
        }
    )
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=transport,
    )

    attributes = client.category_attributes(
        description_category_id="17028922",
        type_id="17028923",
    )

    assert [value["id"] for value in attributes if value["is_required"]] == [
        "85",
        "4191",
    ]
    assert len(transport.calls) == 1
    assert transport.calls[0][0].endswith("/v1/description-category/attribute")
    assert transport.calls[0][2] == {
        "description_category_id": 17028922,
        "type_id": 17028923,
        "language": "DEFAULT",
    }


def test_client_searches_category_and_type_candidates_without_write_call() -> None:
    base_url = "https://api-seller.ozon.ru"
    transport = RecordingTransport(
        {
            f"{base_url}/v1/description-category/tree": {
                "result": [
                    {
                        "description_category_id": 1,
                        "category_name": "Дом и сад",
                        "children": [
                            {
                                "description_category_id": 17028922,
                                "category_name": "Органайзеры для хранения",
                                "children": [
                                    {
                                        "type_id": 17028923,
                                        "type_name": "Органайзер для хранения",
                                        "children": [],
                                    },
                                    {
                                        "type_id": 17028924,
                                        "type_name": "Короб для хранения",
                                        "children": [],
                                    },
                                ],
                            }
                        ],
                    }
                ]
            }
        }
    )
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=transport,
    )

    candidates = client.search_categories(query="короб")

    assert candidates == (
        {
            "category_id": "17028922",
            "category_name": "Органайзеры для хранения",
            "type_id": "17028924",
            "type_name": "Короб для хранения",
            "path": ("Дом и сад", "Органайзеры для хранения"),
        },
    )
    assert len(transport.calls) == 1
    assert transport.calls[0][0].endswith("/v1/description-category/tree")


def test_client_sanitizes_transport_errors() -> None:
    url = "https://api-seller.ozon.ru/v1/seller/info"
    client = OzonReadOnlyClient(
        base_url="https://api-seller.ozon.ru",
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=RecordingTransport({url: RuntimeError("Api-Key secret-key was rejected")}),
    )

    with pytest.raises(OzonReadError) as error:
        client.connection_snapshot()

    assert error.value.code == "OZON_READ_UNAVAILABLE"
    assert "secret-key" not in str(error.value)


def test_client_accepts_current_seller_response_without_seller_id() -> None:
    base_url = "https://api-seller.ozon.ru"
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=RecordingTransport(
            {
                f"{base_url}/v1/seller/info": {"company": {"name": "Current Seller"}},
                f"{base_url}/v2/warehouse/list": {
                    "warehouses": [],
                    "has_next": False,
                    "cursor": "cursor",
                },
            }
        ),
    )

    snapshot = client.connection_snapshot()

    assert snapshot.seller_id is None
    assert snapshot.seller_name == "Current Seller"
    assert snapshot.warehouse_count == 0


def test_client_reads_complete_catalog_pages_and_merges_product_domains() -> None:
    base_url = "https://api-seller.ozon.ru"
    transport = RecordingTransport(
        {
            f"{base_url}/v3/product/list": {
                "result": {
                    "items": [
                        {"product_id": 101, "offer_id": "offer-101"},
                        {"product_id": 102, "offer_id": "offer-102"},
                    ],
                    "last_id": "cursor-2",
                    "total": 2,
                }
            },
            f"{base_url}/v3/product/info/list": {
                "items": [
                    {
                        "id": 101,
                        "offer_id": "offer-101",
                        "name": "Organizer",
                        "description_category_id": 17028922,
                        "type_id": 17028923,
                        "images": ["https://cdn.example/101.jpg"],
                        "statuses": {
                            "is_created": True,
                            "moderate_status": "approved",
                        },
                        "barcodes": ["4600000000101"],
                    },
                    {
                        "id": 102,
                        "offer_id": "offer-102",
                        "name": "Storage bag",
                        "description_category_id": 17028922,
                        "type_id": 17028924,
                        "images": [],
                        "statuses": {
                            "is_created": False,
                            "moderate_status": "declined",
                            "status_description": "Missing attribute",
                        },
                        "barcodes": [],
                    },
                ]
            },
            f"{base_url}/v3/products/info/attributes": {
                "result": [
                    {
                        "id": 101,
                        "offer_id": "offer-101",
                        "attributes": [
                            {
                                "id": 85,
                                "name": "Brand",
                                "values": [{"value": "Guangxu"}],
                            }
                        ],
                    },
                    {
                        "id": 102,
                        "offer_id": "offer-102",
                        "attributes": [],
                    },
                ],
                "last_id": "",
                "total": 2,
            },
        }
    )
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=transport,
    )

    page = client.read_catalog_page(cursor="", limit=100)

    assert page.next_cursor == "cursor-2"
    assert page.total == 2
    assert [item.product_id for item in page.items] == ["101", "102"]
    assert page.items[0].name == "Organizer"
    assert page.items[0].media_urls == ("https://cdn.example/101.jpg",)
    assert page.items[0].barcodes == ("4600000000101",)
    assert page.items[0].moderation_status == "approved"
    assert page.items[0].attributes == (
        {
            "id": 85,
            "name": "Brand",
            "values": [{"value": "Guangxu"}],
        },
    )
    assert page.items[1].moderation_status == "declined"
    assert page.items[1].moderation_message == "Missing attribute"
    assert [call[2] for call in transport.calls] == [
        {"filter": {"visibility": "ALL"}, "last_id": "", "limit": 100},
        {"product_id": [101, 102]},
        {
            "filter": {"product_id": [101, 102], "visibility": "ALL"},
            "limit": 100,
            "sort_dir": "ASC",
        },
    ]


def test_client_rejects_catalog_response_without_result_items() -> None:
    base_url = "https://api-seller.ozon.ru"
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=RecordingTransport(
            {f"{base_url}/v3/product/list": {"result": {"last_id": ""}}}
        ),
    )

    with pytest.raises(OzonReadError) as error:
        client.read_catalog_page(cursor="", limit=100)

    assert error.value.code == "OZON_PRODUCT_LIST_RESPONSE_INVALID"


def test_client_reads_complete_commerce_snapshot_across_current_endpoints() -> None:
    base_url = "https://api-seller.ozon.ru"
    transport = RecordingTransport(
        {
            f"{base_url}/v5/product/info/prices": {
                "items": [
                    {
                        "product_id": 101,
                        "offer_id": "offer-101",
                        "price": {
                            "currency_code": "RUB",
                            "marketing_price": "899.00",
                            "old_price": "1099.00",
                            "retail_price": "999.00",
                            "min_price": "799.00",
                        },
                        "commissions": [{"delivery_amount": 120.5}],
                        "marketing_actions": {"actions": ["summer-sale"]},
                    }
                ],
                "cursor": "",
                "total": 1,
            },
            f"{base_url}/v4/product/info/stocks": {
                "items": [
                    {
                        "product_id": 101,
                        "offer_id": "offer-101",
                        "stocks": [
                            {
                                "sku": 100001,
                                "type": "fbs",
                                "present": 12,
                                "reserved": 2,
                            }
                        ],
                    }
                ],
                "cursor": "",
                "total": 1,
            },
            f"{base_url}/v2/warehouse/list": {
                "warehouses": [
                    {
                        "warehouse_id": 501,
                        "name": "Moscow FBS",
                        "status": "ACTIVE",
                        "is_rfbs": False,
                    }
                ],
                "cursor": "",
                "has_next": False,
            },
            f"{base_url}/v1/actions": {
                "result": [
                    {
                        "id": 701,
                        "title": "Summer sale",
                        "date_start": "2026-07-01T00:00:00Z",
                        "date_end": "2026-08-01T00:00:00Z",
                        "participating_products_count": 1,
                        "potential_products_count": 3,
                    }
                ]
            },
        }
    )
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=transport,
    )

    snapshot = client.read_commerce_snapshot()

    assert len(snapshot.prices) == 1
    assert len(snapshot.stocks) == 1
    assert len(snapshot.warehouses) == 1
    assert len(snapshot.promotions) == 1
    assert snapshot.prices[0]["offer_id"] == "offer-101"
    assert snapshot.stocks[0]["stocks"][0]["present"] == 12
    assert [call[0].removeprefix(base_url) for call in transport.calls] == [
        "/v5/product/info/prices",
        "/v4/product/info/stocks",
        "/v2/warehouse/list",
        "/v1/actions",
    ]


def test_client_keeps_returns_page_size_within_ozon_limit() -> None:
    base_url = "https://api-seller.ozon.ru"
    transport = RecordingTransport(
        {
            f"{base_url}/v3/posting/fbs/list": {
                "result": {"postings": [], "has_next": False}
            },
            f"{base_url}/v2/posting/fbo/list": {"result": []},
            f"{base_url}/v1/returns/list": {"returns": []},
        }
    )
    client = OzonReadOnlyClient(
        base_url=base_url,
        client_id="secret-client",
        api_key="secret-key",
        store_reference="ozon-test",
        transport=transport,
    )

    snapshot = client.read_fulfillment_snapshot()

    assert snapshot.fbs_postings == ()
    assert snapshot.fbo_postings == ()
    assert snapshot.returns == ()
    returns_call = next(
        call for call in transport.calls if call[0].endswith("/v1/returns/list")
    )
    assert returns_call[2] is not None
    assert returns_call[2]["limit"] == 500


def test_url_transport_retries_bounded_transient_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    sleeps: list[int] = []

    class Response:
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def read(self) -> bytes:
            return json.dumps({"warehouses": []}).encode()

    def fake_urlopen(_request: object, *, timeout: float) -> Response:
        nonlocal calls
        assert timeout == 5
        calls += 1
        if calls < 3:
            raise URLError("temporary outage")
        return Response()

    monkeypatch.setattr(ozon_provider, "urlopen", fake_urlopen)
    monkeypatch.setattr(ozon_provider.time, "sleep", sleeps.append)

    result = UrllibJsonTransport().post_json(
        url="https://api-seller.ozon.ru/v2/warehouse/list",
        headers={"Content-Type": "application/json"},
        payload={"limit": 50},
        timeout_seconds=5,
    )

    assert result == {"warehouses": []}
    assert calls == 3
    assert sleeps == [1, 2]
