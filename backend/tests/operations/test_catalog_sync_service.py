from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.catalog_sync import OzonCatalogSyncService
from app.modules.operations.models import (
    PlatformProduct,
    PlatformRawSnapshot,
    PlatformSyncCheckpoint,
    PlatformSyncRun,
)
from app.modules.publication.ozon_provider import (
    OzonCatalogPage,
    OzonCatalogProduct,
    OzonReadError,
)


class CatalogClient:
    def __init__(self, pages: dict[str, OzonCatalogPage]) -> None:
        self.pages = pages
        self.cursors: list[str] = []

    def read_catalog_page(self, *, cursor: str, limit: int = 100) -> OzonCatalogPage:
        assert limit == 100
        self.cursors.append(cursor)
        return self.pages[cursor]


def _sessions() -> sessionmaker[Session]:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _product(product_id: str, offer_id: str, sku: str) -> OzonCatalogProduct:
    return OzonCatalogProduct(
        product_id=product_id,
        offer_id=offer_id,
        name=f"Product {product_id}",
        description_category_id="17028922",
        type_id="17028923",
        visibility="VISIBLE",
        archived=False,
        barcodes=(f"4600{product_id}",),
        media_urls=(f"https://cdn.example/{product_id}.jpg",),
        moderation_status="approved",
        moderation_message=None,
        attributes=({"id": 85, "values": [{"value": "Guangxu"}]},),
        payload={
            "reference": {"product_id": int(product_id), "offer_id": offer_id},
            "detail": {
                "id": int(product_id),
                "offer_id": offer_id,
                "sources": [{"sku": int(sku), "source": "sds"}],
            },
            "attributes": {"id": int(product_id), "attributes": []},
        },
    )


def test_catalog_sync_persists_normalized_products_raw_snapshots_and_checkpoint() -> None:
    sessions = _sessions()
    organization_id = uuid4()
    business_space_id = uuid4()
    store_id = uuid4()
    client = CatalogClient(
        {
            "": OzonCatalogPage(
                items=(_product("101", "offer-101", "9001"),),
                next_cursor="cursor-2",
                total=2,
            ),
            "cursor-2": OzonCatalogPage(
                items=(_product("102", "offer-102", "9002"),),
                next_cursor="",
                total=2,
            ),
        }
    )
    service = OzonCatalogSyncService(
        sessions,
        organization_id=organization_id,
        business_space_id=business_space_id,
        store_id=store_id,
        client=client,
        clock=lambda: datetime(2026, 7, 31, 1, 2, tzinfo=UTC),
    )

    result = service.sync(idempotency_key="catalog-sync-1", requested_by_account_id=uuid4())

    assert result.status == "SUCCEEDED"
    assert result.items_received == 2
    assert result.items_upserted == 2
    assert client.cursors == ["", "cursor-2"]
    with sessions() as session:
        products = session.scalars(
            select(PlatformProduct).order_by(PlatformProduct.external_product_id)
        ).all()
        assert [item.external_offer_id for item in products] == [
            "offer-101",
            "offer-102",
        ]
        assert products[0].attributes_json == [
            {"id": 85, "values": [{"value": "Guangxu"}]}
        ]
        assert session.scalar(
            select(func.count()).select_from(PlatformRawSnapshot)
        ) == 2
        checkpoint = session.scalar(select(PlatformSyncCheckpoint))
        assert checkpoint is not None
        assert checkpoint.cursor_state_json == {"cursor": "", "complete": True}
        run = session.scalar(select(PlatformSyncRun))
        assert run is not None
        assert run.status == "SUCCEEDED"


def test_catalog_sync_replays_completed_idempotency_key_without_external_calls() -> None:
    sessions = _sessions()
    client = CatalogClient(
        {"": OzonCatalogPage(items=(), next_cursor="", total=0)}
    )
    service = OzonCatalogSyncService(
        sessions,
        organization_id=uuid4(),
        business_space_id=uuid4(),
        store_id=uuid4(),
        client=client,
    )
    account_id = uuid4()

    first = service.sync(
        idempotency_key="catalog-empty-1",
        requested_by_account_id=account_id,
    )
    replay = service.sync(
        idempotency_key="catalog-empty-1",
        requested_by_account_id=account_id,
    )

    assert first.run_id == replay.run_id
    assert first.status == replay.status == "SUCCEEDED"
    assert client.cursors == [""]


def test_catalog_sync_persists_only_sanitized_provider_failure() -> None:
    sessions = _sessions()

    class FailingClient:
        def read_catalog_page(
            self, *, cursor: str, limit: int = 100
        ) -> OzonCatalogPage:
            del cursor, limit
            raise OzonReadError("OZON_READ_UNAVAILABLE")

    service = OzonCatalogSyncService(
        sessions,
        organization_id=uuid4(),
        business_space_id=uuid4(),
        store_id=uuid4(),
        client=FailingClient(),
    )

    result = service.sync(
        idempotency_key="catalog-failure-1",
        requested_by_account_id=uuid4(),
    )

    assert result.status == "FAILED"
    assert result.safe_error_code == "OZON_READ_UNAVAILABLE"
    with sessions() as session:
        run = session.scalar(select(PlatformSyncRun))
        assert run is not None
        assert run.safe_error_code == "OZON_READ_UNAVAILABLE"
        assert run.error_detail_sha256 is None
