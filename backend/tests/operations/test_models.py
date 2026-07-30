from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint

from app.core.database import Base
from app.model_registry import register_models
from app.modules.tenancy.models import Store


def _constraint_names(table_name: str, constraint_type: type[object]) -> set[str]:
    table = Base.metadata.tables[table_name]
    return {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, constraint_type) and constraint.name is not None
    }


def test_operations_models_register_the_shared_sync_foundation() -> None:
    register_models()

    assert {
        "store_platform_identities",
        "platform_warehouses",
        "platform_sync_runs",
        "platform_sync_checkpoints",
        "platform_raw_snapshots",
    }.issubset(Base.metadata.tables)


def test_store_and_operations_tables_enforce_composite_tenant_scope() -> None:
    register_models()

    assert "uq_stores_id_org_space" in {
        constraint.name
        for constraint in Store.__table__.constraints
        if isinstance(constraint, UniqueConstraint)
    }
    for table_name in {
        "store_platform_identities",
        "platform_warehouses",
        "platform_sync_runs",
        "platform_sync_checkpoints",
        "platform_raw_snapshots",
    }:
        foreign_key_names = _constraint_names(table_name, ForeignKeyConstraint)
        assert f"fk_{table_name}_store_scope" in foreign_key_names


def test_sync_runs_reject_unknown_states_and_non_read_only_modes() -> None:
    register_models()

    names = _constraint_names("platform_sync_runs", CheckConstraint)

    assert "ck_platform_sync_runs_status" in names
    assert "ck_platform_sync_runs_mode" in names
    assert "ck_platform_sync_runs_counts" in names


def test_checkpoints_and_snapshots_have_replay_safe_uniqueness() -> None:
    register_models()

    checkpoint_names = _constraint_names(
        "platform_sync_checkpoints", UniqueConstraint
    )
    snapshot_names = _constraint_names("platform_raw_snapshots", UniqueConstraint)

    assert "uq_platform_sync_checkpoints_resource" in checkpoint_names
    assert "uq_platform_raw_snapshots_idempotency" in snapshot_names


def test_raw_snapshots_are_append_only_by_schema() -> None:
    register_models()
    columns = Base.metadata.tables["platform_raw_snapshots"].c

    assert "received_at" in columns
    assert "observed_at" in columns
    assert "payload_json" in columns
    assert "payload_sha256" in columns
    assert "updated_at" not in columns


def test_platform_catalog_models_keep_product_and_variant_identity_in_store_scope() -> None:
    register_models()

    assert {"platform_products", "platform_product_variants"}.issubset(
        Base.metadata.tables
    )
    product_unique_names = _constraint_names("platform_products", UniqueConstraint)
    variant_unique_names = _constraint_names(
        "platform_product_variants", UniqueConstraint
    )
    variant_foreign_key_names = _constraint_names(
        "platform_product_variants", ForeignKeyConstraint
    )

    assert "uq_platform_products_external_id" in product_unique_names
    assert "uq_platform_products_id_scope" in product_unique_names
    assert "uq_platform_product_variants_external_sku" in variant_unique_names
    assert (
        "fk_platform_product_variants_product_scope" in variant_foreign_key_names
    )


def test_platform_products_store_normalized_catalog_domains_and_source_observation() -> None:
    register_models()
    columns = Base.metadata.tables["platform_products"].c

    assert {
        "external_product_id",
        "external_offer_id",
        "description_category_id",
        "type_id",
        "visibility",
        "moderation_status",
        "moderation_message",
        "barcodes_json",
        "attributes_json",
        "media_json",
        "observed_at",
        "last_sync_run_id",
    }.issubset(columns.keys())
