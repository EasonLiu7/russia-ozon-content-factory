from uuid import UUID

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.model_registry import register_models
from app.modules.operations.models import StorePlatformIdentity
from app.modules.operations.tasks import _ensure_internal_ozon_store
from app.modules.tenancy.constants import (
    INTERNAL_BUSINESS_SPACE_ID,
    INTERNAL_ORGANIZATION_ID,
)
from app.modules.tenancy.models import PlatformConnection, Store


def test_internal_ozon_store_bootstrap_is_idempotent() -> None:
    register_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    first_store_id = _ensure_internal_ozon_store(
        factory,
        organization_id=INTERNAL_ORGANIZATION_ID,
        business_space_id=INTERNAL_BUSINESS_SPACE_ID,
        store_reference="ozon-test",
    )
    second_store_id = _ensure_internal_ozon_store(
        factory,
        organization_id=INTERNAL_ORGANIZATION_ID,
        business_space_id=INTERNAL_BUSINESS_SPACE_ID,
        store_reference="ozon-test",
    )

    assert isinstance(first_store_id, UUID)
    assert second_store_id == first_store_id
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(PlatformConnection)) == 1
        assert session.scalar(select(func.count()).select_from(Store)) == 1
        assert session.scalar(
            select(func.count()).select_from(StorePlatformIdentity)
        ) == 1

    Base.metadata.drop_all(engine)
    engine.dispose()
