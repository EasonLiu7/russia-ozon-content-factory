from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = PROJECT_ROOT / "docs" / "contracts" / "staging-backup-manifest.schema.json"
FORBIDDEN_KEYS = {
    "connection_string",
    "database_url",
    "object_key",
    "password",
    "presigned_url",
    "secret",
    "token",
}


def _valid_manifest() -> dict[str, Any]:
    digest = "a" * 64
    return {
        "schema_version": "1.0",
        "run_id": "t09-backup-20260727T170000Z-deadbeef",
        "created_at": "2026-07-27T17:00:00Z",
        "status": "complete",
        "project": "guangxu-erp-p0-s01-staging",
        "git_sha": "b" * 40,
        "alembic_head": "0008_sku_production_configs",
        "compose_sha256": digest,
        "app_images": {
            "backend": {"ref": f"guangxu-erp-backend:{'b' * 40}", "image_id": digest},
            "frontend": {"ref": f"guangxu-erp-frontend:{'b' * 40}", "image_id": digest},
        },
        "postgres": {
            "filename": "postgres.dump",
            "format": "custom",
            "byte_size": 1024,
            "sha256": digest,
            "table_counts": {
                "accounts": 1,
                "source_products": 2,
                "skus": 5,
                "capture_snapshots": 2,
                "import_jobs": 2,
                "sku_production_configs": 2,
                "audit_events": 10,
            },
        },
        "minio": {
            "filename": "minio-data.tar.gz",
            "byte_size": 2048,
            "sha256": digest,
            "object_count": 3,
            "content_bytes": 4096,
        },
    }


def _all_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in _all_keys(item)}
    if isinstance(value, list):
        return {key for item in value for key in _all_keys(item)}
    return set()


def test_backup_manifest_schema_accepts_only_complete_secret_free_metadata() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    manifest = _valid_manifest()

    validator.validate(manifest)
    assert _all_keys(manifest).isdisjoint(FORBIDDEN_KEYS)


def test_backup_manifest_rejects_unknown_or_sensitive_fields() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    manifest = _valid_manifest()
    manifest["database_url"] = "forbidden"

    errors = list(validator.iter_errors(manifest))

    assert errors
    assert "Additional properties are not allowed" in errors[0].message
