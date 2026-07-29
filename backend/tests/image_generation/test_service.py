from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.model_registry import register_models
from app.modules.catalog.models import SourceProduct
from app.modules.content.models import ContentPackage
from app.modules.image_generation.service import (
    CreateImageJob,
    ImageGenerationService,
    ImageJobError,
)


@pytest.fixture()
def image_service() -> tuple[
    ImageGenerationService,
    sessionmaker[Session],
    UUID,
    UUID,
    UUID,
]:
    register_models()
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    account_id = uuid4()
    organization_id = uuid4()
    product_id = uuid4()
    content_package_id = uuid4()
    with sessions() as session, session.begin():
        session.add(
            SourceProduct(
                id=product_id,
                organization_id=organization_id,
                account_id=account_id,
                source_platform="1688",
                supplier_product_id="123456789",
                canonical_product_url="https://detail.1688.com/offer/123456789.html",
            )
        )
        session.add(
            ContentPackage(
                id=content_package_id,
                organization_id=organization_id,
                account_id=account_id,
                source_product_id=product_id,
                content_draft_id=uuid4(),
                content_draft_version=1,
                digest="a" * 64,
                payload_json={
                    "language": "ru-RU",
                    "title": "Органайзер",
                    "description": "Описание",
                },
                idempotency_key="content-freeze-1",
                frozen_by_account_id=account_id,
            )
        )
    service = ImageGenerationService(
        sessions,
        organization_id=organization_id,
        provider_model="gpt-image-2",
        provider_profile="gpt-image-2-official-key",
        request_price_cny=Decimal("0.30"),
        price_version="marketplace-reference-2026-07",
    )
    return service, sessions, account_id, product_id, content_package_id


def _command(content_package_id: UUID) -> CreateImageJob:
    return CreateImageJob(
        content_package_id=content_package_id,
        sku_id=None,
        image_type="MAIN",
        quantity=2,
        prompt="保持商品结构、颜色与配件数量不变，生成俄语电商白底主图",
        size="2048x2048",
        quality="medium",
        output_format="png",
    )


def test_create_job_binds_frozen_content_and_snapshots_estimated_cost(
    image_service: tuple[
        ImageGenerationService,
        sessionmaker[Session],
        UUID,
        UUID,
        UUID,
    ],
) -> None:
    service, _sessions, account_id, product_id, content_package_id = image_service

    job = service.create_job(
        account_id=account_id,
        actor_id=account_id,
        product_id=product_id,
        command=_command(content_package_id),
        idempotency_key="image-job-1",
        request_id="request-1",
    )

    assert job.product_id == product_id
    assert job.content_package_id == content_package_id
    assert job.provider_model == "gpt-image-2"
    assert job.status == "QUEUED"
    assert job.estimated_cost_microunits == 600_000
    assert job.price_currency == "CNY"


def test_create_job_is_idempotent_and_rejects_reuse_for_other_payload(
    image_service: tuple[
        ImageGenerationService,
        sessionmaker[Session],
        UUID,
        UUID,
        UUID,
    ],
) -> None:
    service, _sessions, account_id, product_id, content_package_id = image_service
    first = service.create_job(
        account_id=account_id,
        actor_id=account_id,
        product_id=product_id,
        command=_command(content_package_id),
        idempotency_key="image-job-1",
        request_id="request-1",
    )
    replay = service.create_job(
        account_id=account_id,
        actor_id=account_id,
        product_id=product_id,
        command=_command(content_package_id),
        idempotency_key="image-job-1",
        request_id="request-2",
    )

    assert replay.id == first.id

    with pytest.raises(ImageJobError) as error:
        service.create_job(
            account_id=account_id,
            actor_id=account_id,
            product_id=product_id,
            command=replace(_command(content_package_id), prompt="another prompt"),
            idempotency_key="image-job-1",
            request_id="request-3",
        )

    assert error.value.code == "IMAGE_JOB_IDEMPOTENCY_REUSED"


def test_create_job_rejects_content_package_from_another_product(
    image_service: tuple[
        ImageGenerationService,
        sessionmaker[Session],
        UUID,
        UUID,
        UUID,
    ],
) -> None:
    service, _sessions, account_id, _product_id, content_package_id = image_service

    with pytest.raises(ImageJobError) as error:
        service.create_job(
            account_id=account_id,
            actor_id=account_id,
            product_id=uuid4(),
            command=_command(content_package_id),
            idempotency_key="image-job-1",
            request_id="request-1",
        )

    assert error.value.code == "IMAGE_CONTENT_PACKAGE_NOT_FOUND"
