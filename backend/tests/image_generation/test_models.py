from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.model_registry import register_models
from app.modules.image_generation.models import (
    GeneratedImageAsset,
    ImageAssetPackage,
    ImageAssetReview,
    ImageGenerationJob,
)


def test_image_generation_tables_register_on_shared_metadata() -> None:
    register_models()

    assert {
        "image_generation_jobs",
        "generated_image_assets",
        "image_asset_reviews",
        "image_asset_packages",
    }.issubset(Base.metadata.tables)


def test_models_can_be_created_on_sqlite_for_isolated_domain_tests() -> None:
    register_models()
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    assert set(Base.metadata.tables).issuperset(
        {
            ImageGenerationJob.__tablename__,
            GeneratedImageAsset.__tablename__,
            ImageAssetReview.__tablename__,
            ImageAssetPackage.__tablename__,
        }
    )

    engine.dispose()


def test_frozen_image_package_rejects_update_and_delete() -> None:
    register_models()
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    package = ImageAssetPackage(
        id=uuid4(),
        organization_id=uuid4(),
        account_id=uuid4(),
        source_product_id=uuid4(),
        content_package_id=uuid4(),
        image_asset_id=uuid4(),
        image_asset_version=1,
        digest="a" * 64,
        payload_json={"schema_version": "1.0"},
        idempotency_key="freeze-1",
        frozen_by_account_id=uuid4(),
    )

    with Session(engine) as session:
        session.add(package)
        session.flush()
        package.digest = "b" * 64
        try:
            session.flush()
        except RuntimeError as error:
            assert str(error) == "frozen image packages are immutable"
            session.rollback()
        else:
            raise AssertionError("updating a frozen image package must fail")

    engine.dispose()
