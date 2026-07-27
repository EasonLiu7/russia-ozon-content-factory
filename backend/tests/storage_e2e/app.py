from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import Depends, Header, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.container import AppContainer
from app.core.database import Base
from app.core.security import AuthenticatedPrincipal
from app.main import create_app
from app.modules.accounts.models import Account
from app.modules.accounts.router import get_current_principal, get_database_session
from app.modules.storage.models import UploadBatch, UploadItem

ACCOUNT_ID = UUID("00000000-0000-0000-0000-000000000151")


class _NoopRedis:
    def close(self) -> None:
        return None


class CorruptObjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: UUID
    client_id: str


def _build_application() -> Any:
    settings = Settings()
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory.begin() as session:
        session.add(
            Account(
                id=ACCOUNT_ID,
                email_normalized="storage-e2e@example.invalid",
                password_hash="not-used-by-storage-e2e",
                is_active=True,
            )
        )

    from app.modules.storage.s3 import S3StorageAdapter, create_s3_client

    internal_client = create_s3_client(
        endpoint_url=str(settings.s3_endpoint_url).rstrip("/"),
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )
    public_client = create_s3_client(
        endpoint_url=str(settings.s3_public_endpoint_url).rstrip("/"),
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )
    container = AppContainer(
        settings=settings,
        session_factory=factory,
        redis_client=cast(Any, _NoopRedis()),
        object_storage=S3StorageAdapter(
            storage_client=internal_client,
            presign_client=public_client,
            bucket=settings.s3_bucket,
        ),
        engine=engine,
        s3_client=internal_client,
        s3_public_client=public_client,
    )
    application = create_app(settings=settings, container=container)
    principal = AuthenticatedPrincipal(
        account_id=ACCOUNT_ID,
        email_normalized="storage-e2e@example.invalid",
        roles=frozenset({"operator"}),
        capabilities=frozenset({"import:create", "import:confirm"}),
    )
    application.dependency_overrides[get_current_principal] = lambda: principal

    @application.post("/__storage_e2e/corrupt", status_code=204)
    def corrupt_object(
        payload: CorruptObjectRequest,
        request: Request,
        _principal: Annotated[
            AuthenticatedPrincipal,
            Depends(get_current_principal),
        ],
        control: Annotated[str, Header(alias="X-Storage-E2E-Control")],
        session: Annotated[Session, Depends(get_database_session)],
    ) -> Response:
        expected_control = os.environ.get("STORAGE_E2E_CONTROL_TOKEN", "")
        if not expected_control or not hmac.compare_digest(control, expected_control):
            return Response(status_code=404)
        item = session.scalar(
            select(UploadItem)
            .join(UploadBatch)
            .where(
                UploadBatch.id == payload.batch_id,
                UploadBatch.account_id == ACCOUNT_ID,
                UploadItem.client_id == payload.client_id,
            )
        )
        if item is None:
            return Response(status_code=404)
        wrong_content = b"corrupt!"
        checksum = base64.b64encode(hashlib.sha256(wrong_content).digest()).decode("ascii")
        storage_client = cast(Any, request.app.state.container.s3_client)
        storage_client.put_object(
            Bucket=settings.s3_bucket,
            Key=item.object_key,
            Body=wrong_content,
            ContentType=item.content_type,
            ChecksumSHA256=checksum,
            IfNoneMatch="*",
        )
        return Response(status_code=204)

    return application


app = _build_application()
