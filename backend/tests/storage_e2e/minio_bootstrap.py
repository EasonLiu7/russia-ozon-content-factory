from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]


def build_cors_configuration(app_origin: str) -> dict[str, object]:
    if app_origin != "http://127.0.0.1:18080":
        raise ValueError("storage E2E bootstrap requires the fixed allowed origin")
    return {
        "CORSRules": [
            {
                "AllowedOrigins": [app_origin],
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


def bootstrap() -> None:
    endpoint = _required_environment("S3_ENDPOINT_URL")
    bucket = _required_environment("S3_BUCKET")
    region = _required_environment("S3_REGION")
    access_key = _required_environment("S3_ACCESS_KEY_ID")
    secret_key = _required_environment("S3_SECRET_ACCESS_KEY")
    app_origin = _required_environment("APP_ORIGIN")
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as error:
        if _error_status(error) != 404:
            raise
        client.create_bucket(Bucket=bucket)
    configure_bucket_cors(
        client,
        bucket=bucket,
        configuration=build_cors_configuration(app_origin),
        allow_proxy_fallback=os.environ.get("STORAGE_E2E_CORS_PROXY_FALLBACK") == "1",
    )


def configure_bucket_cors(
    client: Any,
    *,
    bucket: str,
    configuration: dict[str, object],
    allow_proxy_fallback: bool,
) -> None:
    try:
        client.put_bucket_cors(
            Bucket=bucket,
            CORSConfiguration=configuration,
        )
    except ClientError as error:
        if _error_code(error) == "NotImplemented" and allow_proxy_fallback:
            return
        raise


def _required_environment(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"required storage E2E environment is missing: {name}")
    return value


def _error_status(error: ClientError) -> int | None:
    response: Mapping[str, Any] = error.response
    metadata = response.get("ResponseMetadata")
    if not isinstance(metadata, Mapping):
        return None
    status = metadata.get("HTTPStatusCode")
    return status if isinstance(status, int) else None


def _error_code(error: ClientError) -> str:
    response: Mapping[str, Any] = error.response
    details = response.get("Error")
    if not isinstance(details, Mapping):
        return ""
    code = details.get("Code")
    return code if isinstance(code, str) else ""


if __name__ == "__main__":
    bootstrap()
