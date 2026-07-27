from tests.storage_e2e.minio_bootstrap import build_cors_configuration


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
