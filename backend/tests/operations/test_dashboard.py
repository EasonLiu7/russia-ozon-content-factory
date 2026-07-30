from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.dashboard import build_operations_dashboard
from app.modules.operations.models import (
    PlatformInventoryBalance,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)


def test_dashboard_surfaces_failed_sync_stale_data_and_stock_risk() -> None:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    organization_id, space_id, store_id = uuid4(), uuid4(), uuid4()
    now = datetime(2026, 7, 31, 3, tzinfo=UTC)
    run_id = uuid4()
    with Session(engine) as session:
        session.add(
            PlatformSyncRun(
                id=run_id,
                organization_id=organization_id,
                business_space_id=space_id,
                store_id=store_id,
                platform_code="OZON",
                resource_type="OZON_CATALOG",
                mode="READ_ONLY",
                status="FAILED",
                idempotency_key="failed-1",
                started_at=now - timedelta(days=2),
            )
        )
        session.add(
            PlatformSyncCheckpoint(
                organization_id=organization_id,
                business_space_id=space_id,
                store_id=store_id,
                platform_code="OZON",
                resource_type="OZON_CATALOG",
                cursor_state_json={},
                cursor_sha256="0" * 64,
                watermark_at=now - timedelta(days=2),
                last_successful_run_id=run_id,
                updated_at=now - timedelta(days=2),
            )
        )
        session.add(
            PlatformInventoryBalance(
                organization_id=organization_id,
                business_space_id=space_id,
                store_id=store_id,
                platform_code="OZON",
                external_product_id="1",
                external_sku_id="1",
                stock_type="FBS",
                present_quantity=2,
                reserved_quantity=2,
                observed_at=now,
            )
        )
        session.commit()
        dashboard = build_operations_dashboard(
            session,
            organization_id=organization_id,
            business_space_id=space_id,
            now=now,
        )

    assert dashboard["metrics"]["failed_syncs"] == 1  # type: ignore[index]
    assert dashboard["metrics"]["low_stock"] == 1  # type: ignore[index]
    assert {alert["code"] for alert in dashboard["alerts"]} == {  # type: ignore[union-attr]
        "SYNC_FAILURES",
        "STALE_DATA",
        "LOW_AVAILABLE_STOCK",
    }
    engine.dispose()
