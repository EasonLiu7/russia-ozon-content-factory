from dataclasses import dataclass, field
from typing import Protocol, cast

from redis import Redis
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import create_engine_from_settings, create_session_factory
from app.modules.storage.s3 import S3StorageAdapter, create_s3_client
from app.modules.storage.types import ObjectStorage, PresignedUpload, StoredObjectMetadata


class _Closeable(Protocol):
    def close(self) -> object: ...


class _UnconfiguredObjectStorage:
    """Fail closed for narrow tests that never exercise storage routes."""

    def create_presigned_put(
        self,
        *,
        object_key: str,
        content_type: str,
        byte_size: int,
        checksum_sha256_base64: str,
        expires_seconds: int,
        if_none_match: str,
    ) -> PresignedUpload:
        del (
            object_key,
            content_type,
            byte_size,
            checksum_sha256_base64,
            expires_seconds,
            if_none_match,
        )
        raise RuntimeError("object storage is not configured")

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        del object_key
        raise RuntimeError("object storage is not configured")

    def put_immutable(
        self,
        *,
        object_key: str,
        body: bytes,
        content_type: str,
        checksum_sha256_base64: str,
        if_none_match: str,
    ) -> None:
        del object_key, body, content_type, checksum_sha256_base64, if_none_match
        raise RuntimeError("object storage is not configured")

    def delete_unconfirmed(self, *, object_key: str) -> None:
        del object_key
        raise RuntimeError("object storage is not configured")


@dataclass(slots=True)
class AppContainer:
    settings: Settings
    session_factory: sessionmaker[Session]
    redis_client: Redis
    object_storage: ObjectStorage = field(default_factory=_UnconfiguredObjectStorage)
    engine: Engine | None = None
    s3_client: object | None = None
    s3_public_client: object | None = None

    def close(self) -> None:
        errors: list[Exception] = []
        try:
            cast(_Closeable, self.redis_client).close()
        except Exception as error:
            errors.append(error)
        for client in (self.s3_client, self.s3_public_client):
            if client is None:
                continue
            close_s3 = getattr(client, "close", None)
            if callable(close_s3):
                try:
                    cast(_Closeable, client).close()
                except Exception as error:
                    errors.append(error)
        if self.engine is not None:
            try:
                self.engine.dispose()
            except Exception as error:
                errors.append(error)
        if errors:
            raise errors[0]


def build_container(settings: Settings) -> AppContainer:
    engine = create_engine_from_settings(settings)
    s3_client = create_s3_client(
        endpoint_url=str(settings.s3_endpoint_url).rstrip("/"),
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )
    s3_public_client = create_s3_client(
        endpoint_url=str(settings.s3_public_endpoint_url).rstrip("/"),
        region=settings.s3_region,
        access_key_id=settings.s3_access_key_id,
        secret_access_key=settings.s3_secret_access_key,
    )
    return AppContainer(
        settings=settings,
        session_factory=create_session_factory(engine),
        redis_client=Redis.from_url(settings.redis_url, decode_responses=True),
        object_storage=S3StorageAdapter(
            storage_client=s3_client,
            presign_client=s3_public_client,
            bucket=settings.s3_bucket,
        ),
        engine=engine,
        s3_client=s3_client,
        s3_public_client=s3_public_client,
    )
