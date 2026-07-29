from __future__ import annotations

from base64 import b64encode
from collections.abc import Iterator
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.model_registry import register_models
from app.modules.catalog.models import SourceProduct
from app.modules.content.models import ContentPackage
from app.modules.image_generation.executor import (
    ImageExecutionError,
    ImageJobExecutor,
)
from app.modules.image_generation.models import (
    GeneratedImageAsset,
    ImageGenerationJob,
)
from app.modules.image_generation.provider import (
    ImageGenerationError,
    ImageGenerationRequest,
    ImageGenerationResult,
)
from app.modules.image_generation.service import CreateImageJob, ImageGenerationService
from app.modules.storage.types import StoredObjectMetadata

PNG_BYTES = b"\x89PNG\r\n\x1a\nsynthetic-image-content"


class FakeProvider:
    def __init__(self, results: list[ImageGenerationResult | Exception]) -> None:
        self.results = list(results)
        self.requests: list[ImageGenerationRequest] = []

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        self.requests.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str, str]] = {}

    def put_immutable(
        self,
        *,
        object_key: str,
        body: bytes,
        content_type: str,
        checksum_sha256_base64: str,
        if_none_match: str,
    ) -> None:
        assert if_none_match == "*"
        if object_key in self.objects:
            raise AssertionError("executor attempted to overwrite an object")
        self.objects[object_key] = (body, content_type, checksum_sha256_base64)

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        body, content_type, checksum = self.objects[object_key]
        return StoredObjectMetadata(
            byte_size=len(body),
            content_type=content_type,
            checksum_sha256_base64=checksum,
        )

    def create_presigned_put(self, **_kwargs: object) -> object:
        raise AssertionError("not used")

    def delete_unconfirmed(self, *, object_key: str) -> None:
        raise AssertionError(object_key)


class FakeFetcher:
    def __init__(self, body: bytes = PNG_BYTES) -> None:
        self.body = body
        self.urls: list[str] = []

    def fetch(self, *, url: str, timeout_seconds: float, max_bytes: int) -> bytes:
        self.urls.append(url)
        assert timeout_seconds <= 30
        assert max_bytes == 20 * 1024 * 1024
        return self.body


@pytest.fixture()
def queued_job() -> Iterator[tuple[sessionmaker[Session], UUID, UUID, UUID, UUID]]:
    register_models()
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    organization_id = uuid4()
    account_id = uuid4()
    product_id = uuid4()
    package_id = uuid4()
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
                id=package_id,
                organization_id=organization_id,
                account_id=account_id,
                source_product_id=product_id,
                content_draft_id=uuid4(),
                content_draft_version=1,
                digest="a" * 64,
                payload_json={"title": "Органайзер"},
                idempotency_key="content-package",
                frozen_by_account_id=account_id,
            )
        )
    creator = ImageGenerationService(
        sessions,
        organization_id=organization_id,
        provider_model="gpt-image-2",
        provider_profile="gpt-image-2-official-key",
        request_price_cny=Decimal("0.30"),
        price_version="marketplace-reference-2026-07",
    )
    job = creator.create_job(
        account_id=account_id,
        actor_id=account_id,
        product_id=product_id,
        command=CreateImageJob(
            content_package_id=package_id,
            sku_id=None,
            image_type="MAIN",
            quantity=2,
            prompt="synthetic prompt",
            size="1024x1024",
            quality="medium",
            output_format="png",
        ),
        idempotency_key="job-1",
        request_id="request-create",
    )
    try:
        yield sessions, organization_id, account_id, product_id, job.id
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_executor_refuses_to_call_provider_when_feature_is_disabled(
    queued_job: tuple[sessionmaker[Session], UUID, UUID, UUID, UUID],
) -> None:
    sessions, organization_id, account_id, _product_id, job_id = queued_job
    provider = FakeProvider(
        [ImageGenerationResult(base64_data=b64encode(PNG_BYTES).decode(), remote_url=None)]
    )

    with pytest.raises(ImageExecutionError) as error:
        ImageJobExecutor(
            sessions,
            organization_id=organization_id,
            enabled=False,
            provider=provider,
            storage=FakeStorage(),
            fetcher=FakeFetcher(),
        ).execute(account_id=account_id, job_id=job_id, request_id="request-execute")

    assert error.value.code == "AI_IMAGE_PROVIDER_DISABLED"
    assert provider.requests == []


def test_executor_materializes_all_outputs_and_marks_job_succeeded(
    queued_job: tuple[sessionmaker[Session], UUID, UUID, UUID, UUID],
) -> None:
    sessions, organization_id, account_id, _product_id, job_id = queued_job
    encoded = b64encode(PNG_BYTES).decode()
    provider = FakeProvider(
        [
            ImageGenerationResult(base64_data=encoded, remote_url=None),
            ImageGenerationResult(
                base64_data=None,
                remote_url="https://cdn.example.com/result.png",
            ),
        ]
    )
    storage = FakeStorage()
    fetcher = FakeFetcher()

    assets = ImageJobExecutor(
        sessions,
        organization_id=organization_id,
        enabled=True,
        provider=provider,
        storage=storage,
        fetcher=fetcher,
    ).execute(account_id=account_id, job_id=job_id, request_id="request-execute")

    assert [asset.version for asset in assets] == [1, 2]
    assert len(storage.objects) == 1
    assert assets[0].object_key == assets[1].object_key
    assert fetcher.urls == ["https://cdn.example.com/result.png"]
    with sessions() as session:
        assert session.get(ImageGenerationJob, job_id).status == "SUCCEEDED"
        assert (
            len(
                session.scalars(
                    select(GeneratedImageAsset).where(
                        GeneratedImageAsset.generation_job_id == job_id
                    )
                ).all()
            )
            == 2
        )


def test_executor_retries_one_transient_failure_then_marks_failed(
    queued_job: tuple[sessionmaker[Session], UUID, UUID, UUID, UUID],
) -> None:
    sessions, organization_id, account_id, _product_id, job_id = queued_job
    provider = FakeProvider(
        [
            ImageGenerationError("AI_IMAGE_PROVIDER_UNAVAILABLE"),
            ImageGenerationError("AI_IMAGE_PROVIDER_UNAVAILABLE"),
        ]
    )

    with pytest.raises(ImageExecutionError) as error:
        ImageJobExecutor(
            sessions,
            organization_id=organization_id,
            enabled=True,
            provider=provider,
            storage=FakeStorage(),
            fetcher=FakeFetcher(),
        ).execute(account_id=account_id, job_id=job_id, request_id="request-execute")

    assert error.value.code == "AI_IMAGE_PROVIDER_UNAVAILABLE"
    assert len(provider.requests) == 2
    with sessions() as session:
        assert session.get(ImageGenerationJob, job_id).status == "FAILED"
        assert session.get(ImageGenerationJob, job_id).failure_code == (
            "AI_IMAGE_PROVIDER_UNAVAILABLE"
        )
