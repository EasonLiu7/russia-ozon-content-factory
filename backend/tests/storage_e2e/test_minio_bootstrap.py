from typing import Any

import pytest
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from tests.storage_e2e.minio_bootstrap import (
    build_cors_configuration,
    configure_bucket_cors,
)


class CorsClient:
    def __init__(self, error: ClientError) -> None:
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def put_bucket_cors(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)
        raise self.error


def _client_error(code: str, status: int) -> ClientError:
    return ClientError(
        {
            "Error": {"Code": code, "Message": "test-only"},
            "ResponseMetadata": {"HTTPStatusCode": status},
        },
        "PutBucketCors",
    )


def test_cors_configuration_is_exact_and_never_uses_wildcards() -> None:
    configuration = build_cors_configuration("http://127.0.0.1:18080")

    assert configuration == {
        "CORSRules": [
            {
                "AllowedOrigins": ["http://127.0.0.1:18080"],
                "AllowedMethods": ["PUT"],
                "AllowedHeaders": [
                    "Content-Type",
                    "If-None-Match",
                    "x-amz-checksum-sha256",
                ],
                "ExposeHeaders": ["ETag"],
                "MaxAgeSeconds": 60,
            }
        ]
    }


def test_not_implemented_uses_proxy_fallback_only_when_explicitly_enabled() -> None:
    client = CorsClient(_client_error("NotImplemented", 501))

    configure_bucket_cors(
        client,
        bucket="test-bucket",
        configuration=build_cors_configuration("http://127.0.0.1:18080"),
        allow_proxy_fallback=True,
    )

    assert len(client.calls) == 1


def test_not_implemented_without_proxy_fallback_is_raised() -> None:
    client = CorsClient(_client_error("NotImplemented", 501))

    with pytest.raises(ClientError, match="NotImplemented"):
        configure_bucket_cors(
            client,
            bucket="test-bucket",
            configuration=build_cors_configuration("http://127.0.0.1:18080"),
            allow_proxy_fallback=False,
        )


def test_unexpected_cors_error_is_raised_even_when_proxy_fallback_is_enabled() -> None:
    client = CorsClient(_client_error("AccessDenied", 403))

    with pytest.raises(ClientError, match="AccessDenied"):
        configure_bucket_cors(
            client,
            bucket="test-bucket",
            configuration=build_cors_configuration("http://127.0.0.1:18080"),
            allow_proxy_fallback=True,
        )
