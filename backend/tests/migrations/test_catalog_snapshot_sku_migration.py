from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from io import StringIO
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError


CATALOG_TABLES = {
    "source_products",
    "capture_attempts",
    "capture_snapshots",
    "assets",
    "skus",
    "snapshot_skus",
    "snapshot_sku_assets",
    "sku_identity_candidates",
    "catalog_corrections",
}

CATALOG_TRIGGER_FUNCTIONS = {
    "catalog_guard_snapshot_mutation",
    "catalog_guard_snapshot_child_mutation",
    "catalog_guard_correction_append_only",
    "catalog_guard_correction_supersede",
}

CATALOG_TRIGGERS = {
    "trg_capture_snapshots_immutable",
    "trg_assets_snapshot_immutable",
    "trg_snapshot_skus_snapshot_immutable",
    "trg_snapshot_sku_assets_snapshot_immutable",
    "trg_catalog_corrections_append_only",
    "trg_catalog_corrections_supersede_guard",
}

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32


def _column_sets(items: Iterable[dict[str, object]]) -> set[tuple[str, ...]]:
    return {tuple(item["column_names"]) for item in items}  # type: ignore[arg-type]


def test_catalog_migration_is_the_registered_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == "0010_billing_resource_contracts"
    revision = script.get_revision("0005_catalog_correction_order")
    assert revision is not None
    assert revision.down_revision == "0004_catalog_snapshot_sku"


def test_alembic_revision_identifiers_fit_version_table() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    oversized = {
        revision.revision: len(revision.revision)
        for revision in script.walk_revisions()
        if len(revision.revision) > ALEMBIC_VERSION_NUM_MAX_LENGTH
    }

    assert oversized == {}


def test_event_order_offline_ddl_fails_closed_and_installs_database_guards() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    assert "CREATE SEQUENCE catalog_corrections_event_order_seq" in ddl
    assert "ORDER BY created_at, id" in ddl
    assert "CATALOG_CORRECTION_LEGACY_INVALID" in ddl
    assert "ALTER COLUMN event_order SET NOT NULL" in ddl
    assert "nextval('catalog_corrections_event_order_seq'::regclass)" in ddl
    assert "uq_catalog_corrections_event_order" in ddl
    assert "uq_catalog_corrections_scope_supersedes" in ddl
    assert "CREATE FUNCTION catalog_guard_correction_supersede()" in ddl
    assert "BEFORE INSERT ON catalog_corrections" in ddl
    assert "target.event_order >= NEW.event_order" in ddl
    assert "CATALOG_CORRECTION_SUPERSEDE_INVALID" in ddl


def test_catalog_offline_ddl_contains_immutable_guards_and_reverse_ordered_drops() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    for function_name in CATALOG_TRIGGER_FUNCTIONS:
        assert f"CREATE FUNCTION {function_name}()" in ddl
    for trigger_name in CATALOG_TRIGGERS:
        assert f"CREATE TRIGGER {trigger_name}" in ddl
    assert "CATALOG_SNAPSHOT_IMMUTABLE" in ddl
    assert "CATALOG_CORRECTION_APPEND_ONLY" in ddl
    assert "NEW.snapshot_id IS DISTINCT FROM OLD.snapshot_id" in ddl
    assert "WHERE id = NEW.snapshot_id" in ddl
    for table_name in ("assets", "snapshot_skus", "snapshot_sku_assets"):
        assert (
            f"BEFORE INSERT OR UPDATE OR DELETE ON {table_name}" in ddl
        )

    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    command.downgrade(config, "head:base", sql=True)
    ddl = output.getvalue()
    trigger_drop = ddl.index("DROP TRIGGER trg_capture_snapshots_immutable")
    function_drop = ddl.index("DROP FUNCTION catalog_guard_snapshot_mutation()")
    table_drop = ddl.index("DROP TABLE capture_snapshots")
    assert trigger_drop < function_drop < table_drop


def test_catalog_migration_creates_nine_tables_jsonb_constraints_and_indexes(
    migrated_connection: Connection,
) -> None:
    inspector = inspect(migrated_connection)
    assert CATALOG_TABLES <= set(inspector.get_table_names())

    for table_name in CATALOG_TABLES:
        columns = {column["name"]: column for column in inspector.get_columns(table_name)}
        assert "account_id" in columns
    for table_name, column_name in (
        ("capture_snapshots", "manifest_json"),
        ("snapshot_skus", "attributes_json"),
        ("snapshot_sku_assets", "evidence_json"),
        ("sku_identity_candidates", "evidence_json"),
        ("catalog_corrections", "payload_json"),
    ):
        columns = {column["name"]: column for column in inspector.get_columns(table_name)}
        assert str(columns[column_name]["type"]) == "JSONB"

    assert ("account_id", "source_product_id", "supplier_sku_id") in _column_sets(
        inspector.get_indexes("skus")
    )
    assert any(
        index["name"] == "ux_skus_account_source_supplier" and index["unique"]
        for index in inspector.get_indexes("skus")
    )
    assert {
        "fk_snapshot_skus_account_source_snapshot",
        "fk_snapshot_skus_account_source_sku",
    } <= {item["name"] for item in inspector.get_foreign_keys("snapshot_skus")}
    assert {
        "fk_snapshot_sku_assets_account_snapshot_snapshot_sku",
        "fk_snapshot_sku_assets_account_snapshot_asset",
    } <= {item["name"] for item in inspector.get_foreign_keys("snapshot_sku_assets")}
    snapshot_sku_columns = {
        column["name"]: column for column in inspector.get_columns("snapshot_skus")
    }
    assert snapshot_sku_columns["supplier_sku_name_zh"]["nullable"] is True
    correction_columns = {
        column["name"]: column for column in inspector.get_columns("catalog_corrections")
    }
    assert correction_columns["decision_type"]["type"].length == 19
    assert "ck_catalog_corrections_actor_account" in {
        item["name"] for item in inspector.get_check_constraints("catalog_corrections")
    }
    assert "ck_sku_identity_candidates_decider_account" in {
        item["name"] for item in inspector.get_check_constraints("sku_identity_candidates")
    }
    candidate_columns = {
        column["name"]: column
        for column in inspector.get_columns("sku_identity_candidates")
    }
    assert candidate_columns["snapshot_id"]["nullable"] is False
    candidate_foreign_keys = {
        item["name"]: item
        for item in inspector.get_foreign_keys("sku_identity_candidates")
    }
    assert (
        candidate_foreign_keys["fk_sku_identity_candidates_account_source_snapshot"][
            "referred_columns"
        ]
        == ["account_id", "source_product_id", "id"]
    )
    candidate_unique = next(
        item
        for item in inspector.get_unique_constraints("sku_identity_candidates")
        if item["name"] == "uq_sku_identity_candidates_pair"
    )
    assert candidate_unique["column_names"] == [
        "source_product_id",
        "snapshot_id",
        "candidate_sku_id",
        "existing_sku_id",
    ]


def test_catalog_migration_accepts_a_minimal_valid_graph(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    migrated_connection.commit()

    assert migrated_connection.scalar(text("SELECT count(*) FROM source_products")) == 1
    assert migrated_connection.scalar(text("SELECT count(*) FROM capture_snapshots")) == 1
    assert migrated_connection.scalar(text("SELECT count(*) FROM snapshot_sku_assets")) == 1
    assert graph["snapshot_id"] is not None


def test_catalog_migration_rejects_cross_scope_duplicate_and_invalid_values(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    other_account_id = _insert_account(migrated_connection)
    second_sku_id = uuid4()
    migrated_connection.execute(
        text(
            """INSERT INTO skus
            (id, account_id, source_product_id, supplier_sku_id, identity_kind,
             identity_value, identity_needs_review, lifecycle_status, last_seen_snapshot_id,
             row_version)
            VALUES (:id, :account_id, :source_product_id, 'sku-2', 'SUPPLIER_ID',
                    'sku-2', false, 'ACTIVE', :snapshot_id, 1)"""
        ),
        {
            "id": second_sku_id,
            "account_id": graph["account_id"],
            "source_product_id": graph["source_product_id"],
            "snapshot_id": graph["snapshot_id"],
        },
    )
    bad_dimension_upload_item_id = uuid4()
    migrated_connection.execute(
        text(
            """INSERT INTO upload_items
            (id, batch_id, client_id, object_key, original_filename, content_type,
             byte_size, sha256_hex, checksum_sha256_base64, status, cleanup_attempts)
            VALUES (:id, :batch_id, 'bad-size', 'object/bad', 'bad.jpg', 'image/jpeg',
                    1, :sha, :checksum, 'confirmed', 0)"""
        ),
        {
            "id": bad_dimension_upload_item_id,
            "batch_id": graph["batch_id"],
            "sha": "c" * 64,
            "checksum": "qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqo=",
        },
    )
    migrated_connection.commit()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(
            text(
                """INSERT INTO sku_identity_candidates
                (id, account_id, source_product_id, snapshot_id,
                 candidate_sku_id, existing_sku_id,
                 reason, confidence, evidence_json, status, decided_by_account_id, decided_at)
                VALUES (:id, :account_id, :source_product_id, :snapshot_id, :candidate_sku_id,
                        :existing_sku_id, 'review', 1.0000, CAST('{}' AS JSONB),
                        'CONFIRMED_SAME', :decided_by_account_id, CURRENT_TIMESTAMP)"""
            ),
            {
                "id": uuid4(),
                "account_id": graph["account_id"],
                "source_product_id": graph["source_product_id"],
                "snapshot_id": graph["snapshot_id"],
                "candidate_sku_id": graph["sku_id"],
                "existing_sku_id": second_sku_id,
                "decided_by_account_id": other_account_id,
            },
        )
    migrated_connection.rollback()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(
            text(
                """INSERT INTO catalog_corrections
                (id, account_id, source_product_id, snapshot_id, decision_type,
                 sku_id, payload_json, reason, actor_account_id, request_id,
                 before_digest, after_digest)
                VALUES (:id, :account_id, :source_product_id, :snapshot_id,
                        'SKU_STATUS_CHANGE', :sku_id, CAST('{}' AS JSONB), 'status review',
                        :actor_account_id, 'request-cross-actor', :before, :after)"""
            ),
            {
                "id": uuid4(),
                "account_id": graph["account_id"],
                "source_product_id": graph["source_product_id"],
                "snapshot_id": graph["snapshot_id"],
                "sku_id": graph["sku_id"],
                "actor_account_id": other_account_id,
                "before": "f" * 64,
                "after": "0" * 64,
            },
        )
    migrated_connection.rollback()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(
            text(
                """INSERT INTO snapshot_skus
                (id, account_id, source_product_id, snapshot_id, sku_id,
                 supplier_sku_name_zh, attributes_json, attributes_digest)
                VALUES (:id, :account_id, :source_product_id, :snapshot_id, :sku_id,
                        'cross account', CAST('{}' AS JSONB), :digest)"""
            ),
            {
                "id": uuid4(),
                "account_id": other_account_id,
                "source_product_id": graph["source_product_id"],
                "snapshot_id": graph["snapshot_id"],
                "sku_id": graph["sku_id"],
                "digest": "b" * 64,
            },
        )
    migrated_connection.rollback()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(
            text(
                """INSERT INTO source_products
                (id, account_id, source_platform, supplier_product_id,
                 canonical_product_url, row_version)
                VALUES (:id, :account_id, '1688', '123456', 'https://example.test/p', 1)"""
            ),
            {"id": uuid4(), "account_id": graph["account_id"]},
        )
    migrated_connection.rollback()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(
            text(
                """INSERT INTO assets
                (id, account_id, snapshot_id, upload_item_id, client_id, kind,
                 object_key, sha256_hex, content_type, byte_size, width_px, height_px)
                VALUES (:id, :account_id, :snapshot_id, :upload_item_id, 'bad-size',
                        'product_image', 'object/bad', :sha, 'image/jpeg', 1, 100, NULL)"""
            ),
            {
                "id": uuid4(),
                "account_id": graph["account_id"],
                "snapshot_id": graph["snapshot_id"],
                "upload_item_id": bad_dimension_upload_item_id,
                "sha": "c" * 64,
            },
        )
    migrated_connection.rollback()

    with pytest.raises(DBAPIError):
        migrated_connection.execute(
            text(
                """INSERT INTO catalog_corrections
                (id, account_id, source_product_id, snapshot_id, decision_type,
                 sku_id, asset_id, related_sku_id, payload_json, reason,
                 actor_account_id, request_id, before_digest, after_digest)
                VALUES (:id, :account_id, :source_product_id, :snapshot_id,
                        'SKU_STATUS_CHANGE', NULL, :asset_id, NULL, CAST('{}' AS JSONB),
                        'invalid target', :account_id, 'request-invalid', :before, :after)"""
            ),
            {
                "id": uuid4(),
                "account_id": graph["account_id"],
                "source_product_id": graph["source_product_id"],
                "snapshot_id": graph["snapshot_id"],
                "asset_id": graph["asset_id"],
                "before": "d" * 64,
                "after": "e" * 64,
            },
        )
    migrated_connection.rollback()


def test_catalog_snapshot_allows_only_draft_to_confirmed_transition(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    migrated_connection.commit()

    migrated_connection.execute(
        text(
            """UPDATE capture_snapshots
            SET status = 'CONFIRMED', confirmed_at = CURRENT_TIMESTAMP
            WHERE id = :snapshot_id"""
        ),
        {"snapshot_id": graph["snapshot_id"]},
    )
    migrated_connection.commit()

    row = migrated_connection.execute(
        text("SELECT status, confirmed_at FROM capture_snapshots WHERE id = :snapshot_id"),
        {"snapshot_id": graph["snapshot_id"]},
    ).one()
    assert row.status == "CONFIRMED"
    assert row.confirmed_at is not None


def test_catalog_snapshot_rejects_draft_field_update(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    migrated_connection.commit()

    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        "UPDATE capture_snapshots SET semantic_digest = :value WHERE id = :id",
        {"id": graph["snapshot_id"], "value": "e" * 64},
        "capture_snapshots",
        graph["snapshot_id"],
        "CATALOG_SNAPSHOT_IMMUTABLE",
    )
    assert migrated_connection.scalar(
        text("SELECT semantic_digest FROM capture_snapshots WHERE id = :id"),
        {"id": graph["snapshot_id"]},
    ) == "b" * 64


@pytest.mark.parametrize(
    ("assignment", "params"),
    [
        ("semantic_digest = :value", {"value": "e" * 64}),
        ("manifest_json = CAST(:value AS JSONB)", {"value": '{"changed": true}'}),
        ("status = 'DRAFT'", {}),
        ("confirmed_at = confirmed_at + INTERVAL '1 second'", {}),
    ],
)
def test_catalog_snapshot_rejects_confirmed_updates(
    migrated_connection: Connection,
    assignment: str,
    params: dict[str, object],
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    _confirm_snapshot(migrated_connection, graph["snapshot_id"])
    migrated_connection.commit()

    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        f"UPDATE capture_snapshots SET {assignment} WHERE id = :id",
        {"id": graph["snapshot_id"]} | params,
        "capture_snapshots",
        graph["snapshot_id"],
        "CATALOG_SNAPSHOT_IMMUTABLE",
    )
    assert migrated_connection.scalar(
        text("SELECT status FROM capture_snapshots WHERE id = :id"),
        {"id": graph["snapshot_id"]},
    ) == "CONFIRMED"


def test_catalog_snapshot_rejects_confirmed_delete(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    _confirm_snapshot(migrated_connection, graph["snapshot_id"])
    migrated_connection.commit()

    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        "DELETE FROM capture_snapshots WHERE id = :id",
        {"id": graph["snapshot_id"]},
        "capture_snapshots",
        graph["snapshot_id"],
        "CATALOG_SNAPSHOT_IMMUTABLE",
    )


@pytest.mark.parametrize(
    ("table_name", "id_column", "graph_key", "assignment"),
    [
        ("assets", "id", "asset_id", "object_key = 'object/changed'"),
        ("snapshot_skus", "id", "snapshot_sku_id", "supplier_sku_name_zh = '蓝色'"),
        (
            "snapshot_sku_assets",
            "asset_id",
            "asset_id",
            "confidence = 0.5000",
        ),
    ],
)
def test_confirmed_snapshot_children_reject_update_and_delete(
    migrated_connection: Connection,
    table_name: str,
    id_column: str,
    graph_key: str,
    assignment: str,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    _confirm_snapshot(migrated_connection, graph["snapshot_id"])
    migrated_connection.commit()
    row_id = graph[graph_key]

    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        f"UPDATE {table_name} SET {assignment} WHERE {id_column} = :id",
        {"id": row_id},
        table_name,
        row_id,
        "CATALOG_SNAPSHOT_IMMUTABLE",
        id_column=id_column,
    )
    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        f"DELETE FROM {table_name} WHERE {id_column} = :id",
        {"id": row_id},
        table_name,
        row_id,
        "CATALOG_SNAPSHOT_IMMUTABLE",
        id_column=id_column,
    )


@pytest.mark.parametrize("table_name", ["assets", "snapshot_skus", "snapshot_sku_assets"])
def test_confirmed_snapshot_children_reject_direct_insert(
    migrated_connection: Connection,
    table_name: str,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    if table_name == "snapshot_sku_assets":
        second_sku_id = uuid4()
        second_snapshot_sku_id = uuid4()
        migrated_connection.execute(
            text(
                """INSERT INTO skus
                (id, account_id, source_product_id, supplier_sku_id, identity_kind,
                 identity_value, identity_needs_review, lifecycle_status,
                 last_seen_snapshot_id, row_version)
                VALUES (:id, :account_id, :source_product_id, 'sku-insert',
                        'SUPPLIER_ID', 'sku-insert', false, 'ACTIVE', :snapshot_id, 1)"""
            ),
            {
                "id": second_sku_id,
                "account_id": graph["account_id"],
                "source_product_id": graph["source_product_id"],
                "snapshot_id": graph["snapshot_id"],
            },
        )
        migrated_connection.execute(
            text(
                """INSERT INTO snapshot_skus
                (id, account_id, source_product_id, snapshot_id, sku_id,
                 supplier_sku_id_observed, attributes_json, attributes_digest)
                VALUES (:id, :account_id, :source_product_id, :snapshot_id, :sku_id,
                        'sku-insert', CAST('{}' AS JSONB), :digest)"""
            ),
            {
                "id": second_snapshot_sku_id,
                "account_id": graph["account_id"],
                "source_product_id": graph["source_product_id"],
                "snapshot_id": graph["snapshot_id"],
                "sku_id": second_sku_id,
                "digest": "6" * 64,
            },
        )
    _confirm_snapshot(migrated_connection, graph["snapshot_id"])
    migrated_connection.commit()

    with pytest.raises(DBAPIError) as exc_info:
        if table_name == "assets":
            upload_item_id = uuid4()
            migrated_connection.execute(
                text(
                    """INSERT INTO upload_items
                    (id, batch_id, client_id, object_key, original_filename,
                     content_type, byte_size, sha256_hex, checksum_sha256_base64,
                     status, cleanup_attempts)
                    VALUES (:id, :batch_id, 'insert-asset', 'object/insert-asset',
                            'insert.jpg', 'image/jpeg', 1, :sha, :checksum,
                            'confirmed', 0)"""
                ),
                {
                    "id": upload_item_id,
                    "batch_id": graph["batch_id"],
                    "sha": "5" * 64,
                    "checksum": "qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqo=",
                },
            )
            migrated_connection.execute(
                text(
                    """INSERT INTO assets
                    (id, account_id, snapshot_id, upload_item_id, client_id, kind,
                     object_key, sha256_hex, content_type, byte_size)
                    VALUES (:id, :account_id, :snapshot_id, :upload_item_id,
                            'insert-asset', 'product_image', 'object/insert-asset',
                            :sha, 'image/jpeg', 1)"""
                ),
                {
                    "id": uuid4(),
                    "account_id": graph["account_id"],
                    "snapshot_id": graph["snapshot_id"],
                    "upload_item_id": upload_item_id,
                    "sha": "5" * 64,
                },
            )
        elif table_name == "snapshot_skus":
            sku_id = uuid4()
            migrated_connection.execute(
                text(
                    """INSERT INTO skus
                    (id, account_id, source_product_id, supplier_sku_id,
                     identity_kind, identity_value, identity_needs_review,
                     lifecycle_status, last_seen_snapshot_id, row_version)
                    VALUES (:id, :account_id, :source_product_id, 'sku-direct',
                            'SUPPLIER_ID', 'sku-direct', false, 'ACTIVE',
                            :snapshot_id, 1)"""
                ),
                {
                    "id": sku_id,
                    "account_id": graph["account_id"],
                    "source_product_id": graph["source_product_id"],
                    "snapshot_id": graph["snapshot_id"],
                },
            )
            migrated_connection.execute(
                text(
                    """INSERT INTO snapshot_skus
                    (id, account_id, source_product_id, snapshot_id, sku_id,
                     supplier_sku_id_observed, attributes_json, attributes_digest)
                    VALUES (:id, :account_id, :source_product_id, :snapshot_id,
                            :sku_id, 'sku-direct', CAST('{}' AS JSONB), :digest)"""
                ),
                {
                    "id": uuid4(),
                    "account_id": graph["account_id"],
                    "source_product_id": graph["source_product_id"],
                    "snapshot_id": graph["snapshot_id"],
                    "sku_id": sku_id,
                    "digest": "4" * 64,
                },
            )
        else:
            migrated_connection.execute(
                text(
                    """INSERT INTO snapshot_sku_assets
                    (account_id, snapshot_id, snapshot_sku_id, asset_id,
                     mapping_source, confidence, evidence_json,
                     is_effective_by_source)
                    VALUES (:account_id, :snapshot_id, :snapshot_sku_id, :asset_id,
                            'MANIFEST_EXPLICIT', 1.0000, CAST('{}' AS JSONB), true)"""
                ),
                {
                    "account_id": graph["account_id"],
                    "snapshot_id": graph["snapshot_id"],
                    "snapshot_sku_id": second_snapshot_sku_id,
                    "asset_id": graph["asset_id"],
                },
            )
    assert "CATALOG_SNAPSHOT_IMMUTABLE" in str(exc_info.value)
    migrated_connection.rollback()


@pytest.mark.parametrize(
    ("table_name", "id_column", "graph_key", "assignment"),
    [
        ("assets", "id", "asset_id", "object_key = 'object/changed'"),
        ("snapshot_skus", "id", "snapshot_sku_id", "supplier_sku_name_zh = '蓝色'"),
        (
            "snapshot_sku_assets",
            "asset_id",
            "asset_id",
            "confidence = 0.5000",
        ),
    ],
)
def test_draft_snapshot_children_allow_update_and_delete(
    migrated_connection: Connection,
    table_name: str,
    id_column: str,
    graph_key: str,
    assignment: str,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    migrated_connection.execute(
        text(f"UPDATE {table_name} SET {assignment} WHERE {id_column} = :id"),
        {"id": graph[graph_key]},
    )
    migrated_connection.commit()

    if table_name != "snapshot_sku_assets":
        migrated_connection.execute(
            text("DELETE FROM snapshot_sku_assets WHERE asset_id = :asset_id"),
            {"asset_id": graph["asset_id"]},
        )
    migrated_connection.execute(
        text(f"DELETE FROM {table_name} WHERE {id_column} = :id"),
        {"id": graph[graph_key]},
    )
    migrated_connection.commit()

    assert migrated_connection.scalar(
        text(f"SELECT count(*) FROM {table_name} WHERE {id_column} = :id"),
        {"id": graph[graph_key]},
    ) == 0


@pytest.mark.parametrize(
    ("table_name", "id_column", "graph_key"),
    [
        ("assets", "id", "asset_id"),
        ("snapshot_skus", "id", "snapshot_sku_id"),
        ("snapshot_sku_assets", "asset_id", "asset_id"),
    ],
)
def test_draft_child_cannot_move_to_confirmed_snapshot(
    migrated_connection: Connection,
    table_name: str,
    id_column: str,
    graph_key: str,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    confirmed_snapshot_id = _insert_additional_snapshot(migrated_connection, graph)
    _confirm_snapshot(migrated_connection, confirmed_snapshot_id)
    migrated_connection.commit()

    with pytest.raises(DBAPIError) as exc_info:
        migrated_connection.execute(
            text(
                f"UPDATE {table_name} SET snapshot_id = :new_snapshot_id "
                f"WHERE {id_column} = :id"
            ),
            {"new_snapshot_id": confirmed_snapshot_id, "id": graph[graph_key]},
        )
    assert "CATALOG_SNAPSHOT_IMMUTABLE" in str(exc_info.value)
    migrated_connection.rollback()
    assert migrated_connection.scalar(
        text(f"SELECT snapshot_id FROM {table_name} WHERE {id_column} = :id"),
        {"id": graph[graph_key]},
    ) == graph["snapshot_id"]


def test_catalog_corrections_are_append_only(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    correction_id = _insert_correction(migrated_connection, graph, "request-one")
    migrated_connection.commit()

    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        "UPDATE catalog_corrections SET reason = 'changed' WHERE id = :id",
        {"id": correction_id},
        "catalog_corrections",
        correction_id,
        "CATALOG_CORRECTION_APPEND_ONLY",
    )
    _assert_guard_rejects_and_row_survives(
        migrated_connection,
        "DELETE FROM catalog_corrections WHERE id = :id",
        {"id": correction_id},
        "catalog_corrections",
        correction_id,
        "CATALOG_CORRECTION_APPEND_ONLY",
    )

    second_id = _insert_correction(migrated_connection, graph, "request-two")
    migrated_connection.commit()
    assert migrated_connection.scalar(
        text("SELECT count(*) FROM catalog_corrections WHERE id IN (:first, :second)"),
        {"first": correction_id, "second": second_id},
    ) == 2


def test_event_order_default_unique_and_supersede_trigger(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    first_id = _insert_correction(migrated_connection, graph, "event-order-one")
    second_id = _insert_correction(migrated_connection, graph, "event-order-two")
    migrated_connection.commit()
    orders = list(
        migrated_connection.scalars(
            text(
                "SELECT event_order FROM catalog_corrections "
                "WHERE id IN (:first, :second) ORDER BY event_order"
            ),
            {"first": first_id, "second": second_id},
        )
    )
    assert len(orders) == 2 and orders[0] < orders[1]

    with pytest.raises(DBAPIError):
        _insert_correction(
            migrated_connection,
            graph,
            "duplicate-event-order",
            event_order=orders[0],
        )
    migrated_connection.rollback()

    revoke_id = _insert_revoke(
        migrated_connection, graph, first_id, "valid-revoke"
    )
    migrated_connection.commit()
    assert migrated_connection.scalar(
        text("SELECT event_order FROM catalog_corrections WHERE id = :id"),
        {"id": revoke_id},
    ) > orders[1]

    for target_id, request_id, event_order in (
        (first_id, "duplicate-revoke", None),
        (revoke_id, "revoke-of-revoke", None),
        (second_id, "backward-revoke", 0),
    ):
        with pytest.raises(DBAPIError) as exc_info:
            _insert_revoke(
                migrated_connection,
                graph,
                target_id,
                request_id,
                event_order=event_order,
            )
        assert "CATALOG_CORRECTION_SUPERSEDE_INVALID" in str(exc_info.value)
        migrated_connection.rollback()

    other_snapshot_id = _insert_additional_snapshot(migrated_connection, graph)
    migrated_connection.commit()
    cross_snapshot_graph = {**graph, "snapshot_id": other_snapshot_id}
    with pytest.raises(DBAPIError) as exc_info:
        _insert_revoke(
            migrated_connection,
            cross_snapshot_graph,
            first_id,
            "cross-snapshot-revoke",
        )
    assert "CATALOG_CORRECTION_SUPERSEDE_INVALID" in str(exc_info.value)
    migrated_connection.rollback()


def test_event_order_sequence_is_global_under_concurrent_inserts(
    migrated_connection: Connection, database_url: str
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    migrated_connection.commit()

    def insert_one(request_id: str) -> int:
        engine = create_engine(database_url)
        try:
            with engine.begin() as connection:
                correction_id = _insert_correction(connection, graph, request_id)
                return connection.scalar(
                    text(
                        "SELECT event_order FROM catalog_corrections WHERE id = :id"
                    ),
                    {"id": correction_id},
                )
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as executor:
        orders = list(executor.map(insert_one, ("concurrent-one", "concurrent-two")))

    assert len(set(orders)) == 2


def test_0005_fails_closed_for_duplicate_legacy_supersede(
    alembic_config: Config, database_url: str
) -> None:
    engine = create_engine(database_url)
    try:
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, "0004_catalog_snapshot_sku")
        with engine.begin() as connection:
            graph = _insert_minimal_graph(connection)
            target_id = _insert_correction(connection, graph, "legacy-target")
            _insert_revoke(connection, graph, target_id, "legacy-revoke-one")
            _insert_revoke(connection, graph, target_id, "legacy-revoke-two")

        with pytest.raises(DBAPIError) as exc_info:
            command.upgrade(alembic_config, "head")
        assert "CATALOG_CORRECTION_LEGACY_INVALID" in str(exc_info.value)
    finally:
        engine.dispose()
        command.downgrade(alembic_config, "base")


def test_capture_attempts_completion_update_is_not_guarded(
    migrated_connection: Connection,
) -> None:
    graph = _insert_minimal_graph(migrated_connection)
    attempt_id = uuid4()
    migrated_connection.execute(
        text(
            """INSERT INTO capture_attempts
            (id, account_id, source_product_id, captured_at, collector_version,
             submitted_manifest_digest, outcome)
            VALUES (:id, :account_id, :source_product_id, CURRENT_TIMESTAMP,
                    'collector-1', :digest, 'PENDING')"""
        ),
        {
            "id": attempt_id,
            "account_id": graph["account_id"],
            "source_product_id": graph["source_product_id"],
            "digest": "f" * 64,
        },
    )
    migrated_connection.execute(
        text(
            """UPDATE capture_attempts
            SET outcome = 'FAILED', failure_code = 'TEST_FAILURE',
                completed_at = CURRENT_TIMESTAMP
            WHERE id = :id"""
        ),
        {"id": attempt_id},
    )
    migrated_connection.commit()

    assert migrated_connection.scalar(
        text("SELECT outcome FROM capture_attempts WHERE id = :id"), {"id": attempt_id}
    ) == "FAILED"


def test_catalog_trigger_objects_exist(migrated_connection: Connection) -> None:
    assert CATALOG_TRIGGER_FUNCTIONS <= _catalog_trigger_functions(migrated_connection)
    assert CATALOG_TRIGGERS <= _catalog_triggers(migrated_connection)


def test_catalog_migration_round_trips_base_head_base_head(
    alembic_config: Config, database_url: str
) -> None:
    engine = create_engine(database_url)
    try:
        command.downgrade(alembic_config, "base")
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert CATALOG_TABLES <= set(inspect(connection).get_table_names())
            assert CATALOG_TRIGGER_FUNCTIONS <= _catalog_trigger_functions(connection)
            assert CATALOG_TRIGGERS <= _catalog_triggers(connection)
        command.downgrade(alembic_config, "base")
        with engine.connect() as connection:
            assert CATALOG_TABLES.isdisjoint(inspect(connection).get_table_names())
            assert CATALOG_TRIGGER_FUNCTIONS.isdisjoint(_catalog_trigger_functions(connection))
            assert CATALOG_TRIGGERS.isdisjoint(_catalog_triggers(connection))
        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert CATALOG_TABLES <= set(inspect(connection).get_table_names())
            assert CATALOG_TRIGGER_FUNCTIONS <= _catalog_trigger_functions(connection)
            assert CATALOG_TRIGGERS <= _catalog_triggers(connection)
    finally:
        engine.dispose()
        command.downgrade(alembic_config, "base")


def _catalog_trigger_functions(connection: Connection) -> set[str]:
    return set(
        connection.scalars(
            text(
                """SELECT proname
                FROM pg_proc
                WHERE proname = ANY(:names)"""
            ),
            {"names": list(CATALOG_TRIGGER_FUNCTIONS)},
        )
    )


def _catalog_triggers(connection: Connection) -> set[str]:
    return set(
        connection.scalars(
            text(
                """SELECT tgname
                FROM pg_trigger
                WHERE NOT tgisinternal AND tgname = ANY(:names)"""
            ),
            {"names": list(CATALOG_TRIGGERS)},
        )
    )


def _confirm_snapshot(connection: Connection, snapshot_id: UUID) -> None:
    connection.execute(
        text(
            """UPDATE capture_snapshots
            SET status = 'CONFIRMED', confirmed_at = CURRENT_TIMESTAMP
            WHERE id = :snapshot_id"""
        ),
        {"snapshot_id": snapshot_id},
    )


def _assert_guard_rejects_and_row_survives(
    connection: Connection,
    statement: str,
    params: dict[str, object],
    table_name: str,
    row_id: UUID,
    error_code: str,
    *,
    id_column: str = "id",
) -> None:
    with pytest.raises(DBAPIError) as exc_info:
        connection.execute(text(statement), params)
    assert error_code in str(exc_info.value)
    connection.rollback()
    assert connection.scalar(
        text(f"SELECT count(*) FROM {table_name} WHERE {id_column} = :id"),
        {"id": row_id},
    ) == 1


def _insert_correction(
    connection: Connection,
    graph: dict[str, UUID],
    request_id: str,
    event_order: int | None = None,
) -> UUID:
    correction_id = uuid4()
    event_order_column = ", event_order" if event_order is not None else ""
    event_order_value = ", :event_order" if event_order is not None else ""
    connection.execute(
        text(
            """INSERT INTO catalog_corrections
            (id, account_id, source_product_id, snapshot_id, decision_type,
             sku_id, payload_json, reason, actor_account_id, request_id,
             before_digest, after_digest)"""[:-1]
            + event_order_column
            + ")"
            + """
            VALUES (:id, :account_id, :source_product_id, :snapshot_id,
                    'SKU_STATUS_CHANGE', :sku_id, CAST('{}' AS JSONB), 'status review',
                    :account_id, :request_id, :before, :after"""
            + event_order_value
            + ")"
        ),
        {
            "id": correction_id,
            "account_id": graph["account_id"],
            "source_product_id": graph["source_product_id"],
            "snapshot_id": graph["snapshot_id"],
            "sku_id": graph["sku_id"],
            "request_id": request_id,
            "before": "1" * 64,
            "after": "2" * 64,
            "event_order": event_order,
        },
    )
    return correction_id


def _insert_revoke(
    connection: Connection,
    graph: dict[str, UUID],
    target_id: UUID,
    request_id: str,
    *,
    event_order: int | None = None,
) -> UUID:
    correction_id = uuid4()
    event_order_column = ", event_order" if event_order is not None else ""
    event_order_value = ", :event_order" if event_order is not None else ""
    connection.execute(
        text(
            """INSERT INTO catalog_corrections
            (id, account_id, source_product_id, snapshot_id, decision_type,
             payload_json, reason, supersedes_id, actor_account_id, request_id,
             before_digest, after_digest)"""[:-1]
            + event_order_column
            + ")"
            + """
            VALUES (:id, :account_id, :source_product_id, :snapshot_id,
                    'CORRECTION_REVOKE', CAST('{}' AS JSONB), 'revoke', :target_id,
                    :account_id, :request_id, :before, :after"""
            + event_order_value
            + ")"
        ),
        {
            "id": correction_id,
            "account_id": graph["account_id"],
            "source_product_id": graph["source_product_id"],
            "snapshot_id": graph["snapshot_id"],
            "target_id": target_id,
            "request_id": request_id,
            "before": "3" * 64,
            "after": "4" * 64,
            "event_order": event_order,
        },
    )
    return correction_id


def _insert_additional_snapshot(
    connection: Connection,
    graph: dict[str, UUID],
) -> UUID:
    snapshot_id = uuid4()
    batch_id = uuid4()
    now = datetime.now(timezone.utc)
    connection.execute(
        text(
            """INSERT INTO upload_batches
            (id, snapshot_id, account_id, source_platform, supplier_product_id,
             idempotency_key, request_digest, status, item_count, total_byte_size,
             cleanup_after)
            VALUES (:id, :snapshot_id, :account_id, '1688', '123456', :key,
                    :digest, 'confirmed', 1, 1, :cleanup_after)"""
        ),
        {
            "id": batch_id,
            "snapshot_id": snapshot_id,
            "account_id": graph["account_id"],
            "key": str(batch_id),
            "digest": "8" * 64,
            "cleanup_after": now.replace(year=now.year + 1),
        },
    )
    connection.execute(
        text(
            """INSERT INTO capture_snapshots
            (id, account_id, source_product_id, schema_version, semantic_digest,
             manifest_json, status, first_captured_at)
            VALUES (:id, :account_id, :source_product_id, '1.1', :digest,
                    CAST('{}' AS JSONB), 'DRAFT', :captured_at)"""
        ),
        {
            "id": snapshot_id,
            "account_id": graph["account_id"],
            "source_product_id": graph["source_product_id"],
            "digest": "9" * 64,
            "captured_at": now,
        },
    )
    return snapshot_id


def _insert_account(connection: Connection) -> UUID:
    account_id = uuid4()
    connection.execute(
        text(
            """INSERT INTO accounts (id, email_normalized, password_hash, is_active)
            VALUES (:id, :email, 'test-only-password-hash', true)"""
        ),
        {"id": account_id, "email": f"catalog-{account_id}@example.test"},
    )
    return account_id


def _insert_minimal_graph(connection: Connection) -> dict[str, UUID]:
    account_id = _insert_account(connection)
    source_product_id = uuid4()
    snapshot_id = uuid4()
    batch_id = uuid4()
    upload_item_id = uuid4()
    asset_id = uuid4()
    sku_id = uuid4()
    snapshot_sku_id = uuid4()
    now = datetime.now(timezone.utc)
    connection.execute(
        text(
            """INSERT INTO upload_batches
            (id, snapshot_id, account_id, source_platform, supplier_product_id,
             idempotency_key, request_digest, status, item_count, total_byte_size, cleanup_after)
            VALUES (:id, :snapshot_id, :account_id, '1688', '123456', :key,
                    :digest, 'confirmed', 1, 1, :cleanup_after)"""
        ),
        {
            "id": batch_id,
            "snapshot_id": snapshot_id,
            "account_id": account_id,
            "key": str(batch_id),
            "digest": "a" * 64,
            "cleanup_after": now.replace(year=now.year + 1),
        },
    )
    connection.execute(
        text(
            """INSERT INTO upload_items
            (id, batch_id, client_id, object_key, original_filename, content_type,
             byte_size, sha256_hex, checksum_sha256_base64, status, cleanup_attempts)
            VALUES (:id, :batch_id, 'image-1', 'object/one', 'one.jpg', 'image/jpeg',
                    1, :sha, :checksum, 'confirmed', 0)"""
        ),
        {
            "id": upload_item_id,
            "batch_id": batch_id,
            "sha": "a" * 64,
            "checksum": "qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqo=",
        },
    )
    connection.execute(
        text(
            """INSERT INTO source_products
            (id, account_id, source_platform, supplier_product_id,
             canonical_product_url, row_version)
            VALUES (:id, :account_id, '1688', '123456',
                    'https://detail.1688.com/offer/123456.html', 1)"""
        ),
        {"id": source_product_id, "account_id": account_id},
    )
    connection.execute(
        text(
            """INSERT INTO capture_snapshots
            (id, account_id, source_product_id, schema_version, semantic_digest,
             manifest_json, status, first_captured_at)
            VALUES (:id, :account_id, :source_product_id, '1.1', :digest,
                    CAST('{}' AS JSONB), 'DRAFT', :captured_at)"""
        ),
        {
            "id": snapshot_id,
            "account_id": account_id,
            "source_product_id": source_product_id,
            "digest": "b" * 64,
            "captured_at": now,
        },
    )
    connection.execute(
        text(
            """INSERT INTO capture_attempts
            (id, account_id, source_product_id, upload_batch_id, captured_at,
             collector_version, submitted_manifest_digest, outcome, snapshot_id, completed_at)
            VALUES (:id, :account_id, :source_product_id, :upload_batch_id, :captured_at,
                    'collector-1', :digest, 'CREATED_SNAPSHOT', :snapshot_id, :completed_at)"""
        ),
        {
            "id": uuid4(),
            "account_id": account_id,
            "source_product_id": source_product_id,
            "upload_batch_id": batch_id,
            "captured_at": now,
            "digest": "c" * 64,
            "snapshot_id": snapshot_id,
            "completed_at": now,
        },
    )
    connection.execute(
        text(
            """INSERT INTO assets
            (id, account_id, snapshot_id, upload_item_id, client_id, kind, object_key,
             sha256_hex, content_type, byte_size, width_px, height_px)
            VALUES (:id, :account_id, :snapshot_id, :upload_item_id, 'image-1',
                    'product_image', 'object/one', :sha, 'image/jpeg', 1, 100, 100)"""
        ),
        {
            "id": asset_id,
            "account_id": account_id,
            "snapshot_id": snapshot_id,
            "upload_item_id": upload_item_id,
            "sha": "a" * 64,
        },
    )
    connection.execute(
        text(
            """INSERT INTO skus
            (id, account_id, source_product_id, supplier_sku_id, identity_kind,
             identity_value, identity_needs_review, lifecycle_status, last_seen_snapshot_id,
             row_version)
            VALUES (:id, :account_id, :source_product_id, 'sku-1', 'SUPPLIER_ID',
                    'sku-1', false, 'ACTIVE', :snapshot_id, 1)"""
        ),
        {
            "id": sku_id,
            "account_id": account_id,
            "source_product_id": source_product_id,
            "snapshot_id": snapshot_id,
        },
    )
    connection.execute(
        text(
            """INSERT INTO snapshot_skus
            (id, account_id, source_product_id, snapshot_id, sku_id,
             supplier_sku_id_observed, supplier_sku_name_zh, attributes_json,
             attributes_digest, price_cny, minimum_order_quantity)
            VALUES (:id, :account_id, :source_product_id, :snapshot_id, :sku_id,
                    'sku-1', '红色', CAST('{}' AS JSONB), :digest, :price, :moq)"""
        ),
        {
            "id": snapshot_sku_id,
            "account_id": account_id,
            "source_product_id": source_product_id,
            "snapshot_id": snapshot_id,
            "sku_id": sku_id,
            "digest": "d" * 64,
            "price": Decimal("1.00"),
            "moq": Decimal("1.000"),
        },
    )
    connection.execute(
        text(
            """INSERT INTO snapshot_sku_assets
            (account_id, snapshot_id, snapshot_sku_id, asset_id, mapping_source,
             confidence, evidence_json, is_effective_by_source)
            VALUES (:account_id, :snapshot_id, :snapshot_sku_id, :asset_id,
                    'MANIFEST_EXPLICIT', 1.0000, CAST('{}' AS JSONB), true)"""
        ),
        {
            "account_id": account_id,
            "snapshot_id": snapshot_id,
            "snapshot_sku_id": snapshot_sku_id,
            "asset_id": asset_id,
        },
    )
    return {
        "account_id": account_id,
        "batch_id": batch_id,
        "source_product_id": source_product_id,
        "snapshot_id": snapshot_id,
        "asset_id": asset_id,
        "sku_id": sku_id,
        "snapshot_sku_id": snapshot_sku_id,
    }
