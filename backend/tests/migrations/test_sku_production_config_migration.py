from __future__ import annotations

from io import StringIO
from runpy import run_path
from uuid import UUID

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account
from app.modules.catalog.models import Sku, SourceProduct
from app.modules.catalog.types import SkuIdentityKind
from app.modules.production.models import SkuProductionConfig


REVISION = "0008_sku_production_configs"


def test_sku_production_config_migration_is_registered_head() -> None:
    script = ScriptDirectory.from_config(Config("alembic.ini"))

    assert script.get_current_head() == "0010_billing_resource_contracts"
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == "0007_import_outbox_retry"
    assert len(revision.revision) <= 32


def test_sku_production_config_offline_ddl_creates_bound_tables_and_constraints() -> None:
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)

    command.upgrade(config, "head", sql=True)

    ddl = output.getvalue()
    assert "CREATE TABLE sku_production_configs" in ddl
    assert "CREATE TABLE production_config_commands" in ddl
    assert "fk_sku_production_configs_account_source_sku" in ddl
    assert "fk_sku_production_configs_account_source_dimension_snapshot" in ddl
    assert "uq_production_config_commands_account_key" in ddl
    assert "ck_sku_production_configs_selection_quantities" in ddl
    assert "ck_sku_production_configs_dimension_evidence_digest" in ddl
    assert "lower(dimension_evidence_digest) = dimension_evidence_digest" in ddl

    downgrade_output = StringIO()
    downgrade_config = Config("alembic.ini", output_buffer=downgrade_output)
    command.downgrade(downgrade_config, "0008_sku_production_configs:0007_import_outbox_retry", sql=True)
    downgrade_ddl = downgrade_output.getvalue()
    assert "DROP TABLE production_config_commands" in downgrade_ddl
    assert "DROP TABLE sku_production_configs" in downgrade_ddl


def test_orm_and_migration_share_the_dimension_evidence_digest_check() -> None:
    orm_constraint = next(
        constraint
        for constraint in SkuProductionConfig.__table__.constraints
        if constraint.name == "ck_sku_production_configs_dimension_evidence_digest"
    )
    migration = run_path("migrations/versions/0008_sku_production_configs.py")

    assert str(orm_constraint.sqltext) == migration["DIMENSION_EVIDENCE_DIGEST_CHECK"]


def test_postgresql_0007_to_0008_round_trip_removes_t07_tables_then_recreates_them(
    alembic_config: Config, migrated_connection: Connection
) -> None:
    connection = migrated_connection
    account_id = UUID(int=8_001)
    product_id = UUID(int=8_010)
    sku_id = UUID(int=8_030)
    with Session(bind=connection) as session:
        with session.begin():
            session.add(
                Account(
                    id=account_id,
                    email_normalized="t07-migration@example.test",
                    password_hash="test-only-hash",
                )
            )
            session.flush()
            session.add(
                SourceProduct(
                    id=product_id,
                    account_id=account_id,
                    source_platform="1688",
                    supplier_product_id="t07-migration-product",
                    canonical_product_url="https://detail.1688.com/offer/t07-migration-product.html",
                )
            )
            session.flush()
            session.add(
                Sku(
                    id=sku_id,
                    account_id=account_id,
                    source_product_id=product_id,
                    supplier_sku_id="t07-migration-sku",
                    identity_kind=SkuIdentityKind.SUPPLIER_ID,
                    identity_value="t07-migration-sku",
                    last_seen_snapshot_id=None,
                )
            )
            session.flush()
            session.execute(
                text(
                    """INSERT INTO sku_production_configs
                    (sku_id, account_id, source_product_id, selection_status, main_count,
                     scene_count, benefit_count, dimension_count, usage_count, package_count,
                     comparison_count, row_version)
                    VALUES (:sku_id, :account_id, :product_id, 'SELECTED', 1, 0, 0, 0, 0, 0, 0, 1)"""
                ),
                {"sku_id": sku_id, "account_id": account_id, "product_id": product_id},
            )

    command.downgrade(alembic_config, "0007_import_outbox_retry")
    inspector = inspect(connection)
    assert inspector is not None
    assert {"sku_production_configs", "production_config_commands"}.isdisjoint(
        inspector.get_table_names()
    )
    command.upgrade(alembic_config, REVISION)
    inspector = inspect(connection)
    assert inspector is not None
    assert {"sku_production_configs", "production_config_commands"} <= set(
        inspector.get_table_names()
    )
    command.downgrade(alembic_config, "0007_import_outbox_retry")
    inspector = inspect(connection)
    assert inspector is not None
    assert {"sku_production_configs", "production_config_commands"}.isdisjoint(
        inspector.get_table_names()
    )
    command.upgrade(alembic_config, REVISION)
    inspector = inspect(connection)
    assert inspector is not None
    assert {"sku_production_configs", "production_config_commands"} <= set(
        inspector.get_table_names()
    )
