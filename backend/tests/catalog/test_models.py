from importlib import import_module
from importlib.util import find_spec
from typing import Any

from sqlalchemy import CheckConstraint, FetchedValue, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql, sqlite

from app.modules.catalog.types import (
    AssetKind,
    CandidateStatus,
    CaptureOutcome,
    CorrectionDecisionType,
    MappingSource,
    SkuIdentityKind,
    SkuLifecycleStatus,
    SnapshotStatus,
)


TABLE_NAMES = {
    "SourceProduct": "source_products",
    "CaptureAttempt": "capture_attempts",
    "CaptureSnapshot": "capture_snapshots",
    "Asset": "assets",
    "Sku": "skus",
    "SnapshotSku": "snapshot_skus",
    "SnapshotSkuAsset": "snapshot_sku_assets",
    "SkuIdentityCandidate": "sku_identity_candidates",
    "CatalogCorrection": "catalog_corrections",
}


def _models() -> Any:
    assert find_spec("app.modules.catalog.models") is not None
    return import_module("app.modules.catalog.models")


def _named_constraints(table: Any, kind: type[Any]) -> dict[str, Any]:
    return {
        constraint.name: constraint
        for constraint in table.constraints
        if isinstance(constraint, kind) and constraint.name is not None
    }


def _foreign_keys(table: Any) -> dict[str, ForeignKeyConstraint]:
    return _named_constraints(table, ForeignKeyConstraint)


def test_catalog_models_define_the_nine_approved_tables_and_scope_columns() -> None:
    models = _models()

    assert {
        getattr(models, model_name).__tablename__ for model_name in TABLE_NAMES
    } == set(TABLE_NAMES.values())
    for model_name in TABLE_NAMES:
        table = getattr(models, model_name).__table__
        if table.name != "snapshot_sku_assets":
            assert "id" in table.c
        assert "account_id" in table.c
    assert "source_product_id" in models.SnapshotSku.__table__.c
    assert not models.SkuIdentityCandidate.__table__.c.snapshot_id.nullable
    assert {"account_id", "snapshot_id"} <= set(models.SnapshotSkuAsset.__table__.c.keys())


def test_snapshot_sku_preserves_a_legitimately_missing_supplier_name() -> None:
    models = _models()

    assert models.SnapshotSku.__table__.c.supplier_sku_name_zh.nullable


def test_source_position_is_nullable_reserved_v11_metadata() -> None:
    models = _models()
    column = models.SnapshotSku.__table__.c.source_position

    assert column.nullable
    assert column.comment == (
        "v1.1 reserved source metadata; not accepted from manifests and not identity/order"
    )


def test_correction_event_order_is_server_fetched_without_cross_dialect_sequence() -> None:
    models = _models()
    table = models.CatalogCorrection.__table__
    column = table.c.event_order

    assert not column.nullable
    assert isinstance(column.server_default, FetchedValue)
    assert column.default is None
    assert {
        "uq_catalog_corrections_event_order",
        "uq_catalog_corrections_scope_supersedes",
    } <= set(_named_constraints(table, UniqueConstraint))


def test_catalog_enum_columns_reuse_the_wp01_business_values() -> None:
    models = _models()
    expectations = {
        models.CaptureAttempt.__table__.c.outcome: CaptureOutcome,
        models.CaptureSnapshot.__table__.c.status: SnapshotStatus,
        models.Asset.__table__.c.kind: AssetKind,
        models.Sku.__table__.c.identity_kind: SkuIdentityKind,
        models.Sku.__table__.c.lifecycle_status: SkuLifecycleStatus,
        models.SnapshotSkuAsset.__table__.c.mapping_source: MappingSource,
        models.SkuIdentityCandidate.__table__.c.status: CandidateStatus,
        models.CatalogCorrection.__table__.c.decision_type: CorrectionDecisionType,
    }

    for column, enum_class in expectations.items():
        assert column.type.enums == [item.value for item in enum_class]
        assert "VARCHAR" in str(column.type.compile(dialect=postgresql.dialect()))


def test_json_columns_use_jsonb_on_postgresql_and_json_on_sqlite() -> None:
    models = _models()

    for column in (
        models.CaptureSnapshot.__table__.c.manifest_json,
        models.SnapshotSku.__table__.c.attributes_json,
        models.SnapshotSkuAsset.__table__.c.evidence_json,
        models.SkuIdentityCandidate.__table__.c.evidence_json,
        models.CatalogCorrection.__table__.c.payload_json,
    ):
        assert str(column.type.compile(dialect=postgresql.dialect())) == "JSONB"
        assert str(column.type.compile(dialect=sqlite.dialect())) == "JSON"


def test_catalog_metadata_contains_required_uniques_checks_and_partial_index() -> None:
    models = _models()
    expected_uniques = {
        models.SourceProduct: {
            "uq_source_products_account_platform_supplier",
            "uq_source_products_account_id",
        },
        models.CaptureAttempt: {"uq_capture_attempts_upload_batch_id"},
        models.CaptureSnapshot: {
            "uq_capture_snapshots_source_digest",
            "uq_capture_snapshots_account_id",
            "uq_capture_snapshots_account_source_id",
        },
        models.Asset: {
            "uq_assets_upload_item_id",
            "uq_assets_snapshot_client_id",
            "uq_assets_account_snapshot_id",
        },
        models.Sku: {
            "uq_skus_source_identity",
            "uq_skus_account_source_id",
        },
        models.SnapshotSku: {
            "uq_snapshot_skus_snapshot_sku",
            "uq_snapshot_skus_account_snapshot_id",
        },
        models.SkuIdentityCandidate: {"uq_sku_identity_candidates_pair"},
        models.CatalogCorrection: {"uq_catalog_corrections_account_scope_id"},
    }
    for model, names in expected_uniques.items():
        assert names <= set(_named_constraints(model.__table__, UniqueConstraint))

    expected_checks = {
        models.SourceProduct: {"ck_source_products_platform", "ck_source_products_row_version"},
        models.CaptureAttempt: {"ck_capture_attempts_outcome", "ck_capture_attempts_state"},
        models.CaptureSnapshot: {
            "ck_capture_snapshots_schema_version",
            "ck_capture_snapshots_status",
            "ck_capture_snapshots_confirmation",
        },
        models.Asset: {
            "ck_assets_kind",
            "ck_assets_byte_size",
            "ck_assets_dimensions",
            "ck_assets_content_type",
            "ck_assets_sha256_hex",
        },
        models.Sku: {
            "ck_skus_identity_kind",
            "ck_skus_lifecycle_status",
            "ck_skus_row_version",
        },
        models.SnapshotSku: {
            "ck_snapshot_skus_attributes_digest",
            "ck_snapshot_skus_price",
            "ck_snapshot_skus_minimum_order_quantity",
        },
        models.SnapshotSkuAsset: {
            "ck_snapshot_sku_assets_mapping_source",
            "ck_snapshot_sku_assets_confidence",
            "ck_snapshot_sku_assets_effective_source",
        },
        models.SkuIdentityCandidate: {
            "ck_sku_identity_candidates_distinct",
            "ck_sku_identity_candidates_confidence",
            "ck_sku_identity_candidates_status",
            "ck_sku_identity_candidates_decision",
            "ck_sku_identity_candidates_decider_account",
        },
        models.CatalogCorrection: {
            "ck_catalog_corrections_decision_type",
            "ck_catalog_corrections_distinct_skus",
            "ck_catalog_corrections_not_self_superseding",
            "ck_catalog_corrections_target",
            "ck_catalog_corrections_reason",
            "ck_catalog_corrections_actor_account",
        },
    }
    for model, names in expected_checks.items():
        assert names <= set(_named_constraints(model.__table__, CheckConstraint))

    supplier_index = next(
        index for index in models.Sku.__table__.indexes
        if index.name == "ux_skus_account_source_supplier"
    )
    assert supplier_index.unique
    assert str(supplier_index.dialect_options["postgresql"]["where"]) == (
        "supplier_sku_id IS NOT NULL"
    )


def test_scope_foreign_keys_are_named_composite_and_restrict_delete() -> None:
    models = _models()
    expected = {
        models.CaptureSnapshot: {
            "fk_capture_snapshots_account_source_product",
        },
        models.CaptureAttempt: {
            "fk_capture_attempts_account_source_product",
            "fk_capture_attempts_account_source_snapshot",
            "fk_capture_attempts_upload_batch",
        },
        models.Asset: {
            "fk_assets_account_snapshot",
            "fk_assets_upload_item",
        },
        models.Sku: {
            "fk_skus_account_source_product",
            "fk_skus_account_source_last_snapshot",
        },
        models.SnapshotSku: {
            "fk_snapshot_skus_account_source_snapshot",
            "fk_snapshot_skus_account_source_sku",
        },
        models.SnapshotSkuAsset: {
            "fk_snapshot_sku_assets_account_snapshot_snapshot_sku",
            "fk_snapshot_sku_assets_account_snapshot_asset",
        },
        models.SkuIdentityCandidate: {
            "fk_sku_identity_candidates_account_source_snapshot",
            "fk_sku_identity_candidates_candidate_sku",
            "fk_sku_identity_candidates_existing_sku",
        },
        models.CatalogCorrection: {
            "fk_catalog_corrections_account_source_snapshot",
            "fk_catalog_corrections_sku",
            "fk_catalog_corrections_asset",
            "fk_catalog_corrections_related_sku",
            "fk_catalog_corrections_supersedes",
        },
    }

    for model, names in expected.items():
        foreign_keys = _foreign_keys(model.__table__)
        assert names <= set(foreign_keys)
        assert all(foreign_keys[name].ondelete == "RESTRICT" for name in names)


def test_catalog_correction_target_check_freezes_each_approved_combination() -> None:
    models = _models()
    constraint = _named_constraints(
        models.CatalogCorrection.__table__, CheckConstraint
    )["ck_catalog_corrections_target"]
    sql = str(constraint.sqltext)

    for decision in CorrectionDecisionType:
        assert decision.value in sql
    assert "decision_type IN ('ASSET_INCLUDE', 'ASSET_EXCLUDE')" in sql
    assert "decision_type IN ('SKU_MAPPING_CONFIRM', 'SKU_MAPPING_REJECT')" in sql
    assert "sku_id <> related_sku_id" in sql
    assert "decision_type = 'CORRECTION_REVOKE'" in sql


def test_asset_dimension_check_rejects_a_single_missing_dimension_under_sql_null_logic() -> None:
    models = _models()
    constraint = _named_constraints(
        models.Asset.__table__, CheckConstraint
    )["ck_assets_dimensions"]
    sql = str(constraint.sqltext)

    assert "width_px IS NOT NULL" in sql
    assert "height_px IS NOT NULL" in sql


def test_actor_and_decider_are_bound_to_the_row_account_and_enum_length_matches() -> None:
    models = _models()
    candidate_checks = _named_constraints(
        models.SkuIdentityCandidate.__table__, CheckConstraint
    )
    correction_checks = _named_constraints(
        models.CatalogCorrection.__table__, CheckConstraint
    )

    assert str(candidate_checks["ck_sku_identity_candidates_decider_account"].sqltext) == (
        "decided_by_account_id IS NULL OR decided_by_account_id = account_id"
    )
    assert str(correction_checks["ck_catalog_corrections_actor_account"].sqltext) == (
        "actor_account_id = account_id"
    )
    assert models.CatalogCorrection.__table__.c.decision_type.type.length == 19
