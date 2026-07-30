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
