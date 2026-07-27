from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.modules.storage.s3 import ObjectNotFound, StorageUnavailable
from app.modules.storage.types import PresignedUpload, StoredObjectMetadata


@dataclass
class FakeObjectStorage:
    unavailable: bool = False
    unavailable_keys: set[str] = field(default_factory=set)
    presign_calls: list[str] = field(default_factory=list)
    presign_expiration_seconds: list[int] = field(default_factory=list)
    objects: dict[str, StoredObjectMetadata] = field(default_factory=dict)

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
        assert if_none_match == "*"
        if self.unavailable:
            raise StorageUnavailable(
                "private endpoint?X-Amz-Credential=must-not-leak&X-Amz-Signature=secret"
            )
        self.presign_calls.append(object_key)
        self.presign_expiration_seconds.append(expires_seconds)
        return PresignedUpload(
            url=(
                "https://storage.example.invalid/upload"
                "?X-Amz-Credential=temporary&X-Amz-Signature=temporary"
            ),
            required_headers={
                "Content-Type": content_type,
                "x-amz-checksum-sha256": checksum_sha256_base64,
                "If-None-Match": "*",
            },
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )

    def head(self, *, object_key: str) -> StoredObjectMetadata:
        if self.unavailable or object_key in self.unavailable_keys:
            raise StorageUnavailable("private storage exception must not leak")
        try:
            return self.objects[object_key]
        except KeyError as error:
            raise ObjectNotFound("object does not exist") from error

    def delete_unconfirmed(self, *, object_key: str) -> None:
        self.objects.pop(object_key, None)


@pytest.fixture()
def fake_object_storage() -> FakeObjectStorage:
    return FakeObjectStorage()


@pytest.fixture()
def session() -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as value:
        yield value
        value.rollback()
    Base.metadata.drop_all(engine)
    engine.dispose()
