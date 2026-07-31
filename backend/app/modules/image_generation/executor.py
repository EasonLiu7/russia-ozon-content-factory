from __future__ import annotations

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from dataclasses import dataclass
from hashlib import sha256
from ipaddress import ip_address
import socket
from struct import unpack
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.modules.audit.service import AuditEventDraft, AuditService
from app.modules.image_generation.models import GeneratedImageAsset, ImageGenerationJob
from app.modules.image_generation.provider import (
    ImageGenerationError,
    ImageGenerationRequest,
    ImageGenerationResult,
)
from app.modules.image_generation.storage_key import generated_image_object_key
from app.modules.storage.s3 import ObjectAlreadyExists
from app.modules.storage.types import ObjectStorage
from app.modules.tenancy.constants import INTERNAL_ORGANIZATION_ID

MAX_GENERATED_IMAGE_BYTES = 20 * 1024 * 1024
REMOTE_FETCH_TIMEOUT_SECONDS = 30
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ImageExecutionError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ImageProvider(Protocol):
    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult: ...


class BinaryFetcher(Protocol):
    def fetch(self, *, url: str, timeout_seconds: float, max_bytes: int) -> bytes: ...


class SafeHttpsBinaryFetcher:
    def fetch(self, *, url: str, timeout_seconds: float, max_bytes: int) -> bytes:
        _validate_public_https_url(url)
        request = Request(url, headers={"Accept": "image/png"}, method="GET")
        try:
            with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310
                content_type = response.headers.get_content_type()
                body = bytes(response.read(max_bytes + 1))
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            raise ImageExecutionError("AI_IMAGE_RESULT_DOWNLOAD_FAILED") from error
        if content_type != "image/png":
            raise ImageExecutionError("AI_IMAGE_RESULT_CONTENT_TYPE_INVALID")
        if len(body) > max_bytes:
            raise ImageExecutionError("AI_IMAGE_RESULT_TOO_LARGE")
        return body


@dataclass(frozen=True, slots=True)
class GeneratedImageAssetView:
    id: UUID
    generation_job_id: UUID
    version: int
    object_key: str
    sha256_hex: str
    content_type: str
    byte_size: int
    status: str
    row_version: int


class ImageJobExecutor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        organization_id: UUID = INTERNAL_ORGANIZATION_ID,
        enabled: bool,
        provider: ImageProvider,
        storage: ObjectStorage,
        fetcher: BinaryFetcher | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._sessions = session_factory
        self._organization_id = organization_id
        self._enabled = enabled
        self._provider = provider
        self._storage = storage
        self._fetcher = fetcher or SafeHttpsBinaryFetcher()
        self._audit = audit_service or AuditService()

    def execute(
        self, *, account_id: UUID, job_id: UUID, request_id: str
    ) -> tuple[GeneratedImageAssetView, ...]:
        if not self._enabled:
            raise ImageExecutionError("AI_IMAGE_PROVIDER_DISABLED")
        job = self._claim(account_id, job_id)
        if job.status == "SUCCEEDED":
            return self._list_assets(account_id, job_id)
        request = ImageGenerationRequest(
            prompt=job.prompt,
            size=job.size,
            quality=job.quality,
            output_format=job.output_format,
        )
        materialized: list[tuple[bytes, str, str]] = []
        try:
            for _index in range(job.quantity):
                result = self._generate_with_retry(request)
                body = self._materialize(result)
                digest = sha256(body).hexdigest()
                checksum = b64encode(sha256(body).digest()).decode("ascii")
                materialized.append((body, digest, checksum))
            stored_keys: set[str] = set()
            for body, digest, checksum in materialized:
                object_key = generated_image_object_key(
                    organization_id=self._organization_id,
                    job_id=job.id,
                    sha256_hex=digest,
                    output_format=job.output_format,
                )
                if object_key in stored_keys:
                    continue
                self._put_or_verify(object_key, body, checksum)
                stored_keys.add(object_key)
            return self._complete(account_id, job, materialized, request_id)
        except ImageExecutionError as error:
            self._fail(account_id, job_id, error.code)
            raise
        except Exception as error:
            self._fail(account_id, job_id, "AI_IMAGE_EXECUTION_FAILED")
            raise ImageExecutionError("AI_IMAGE_EXECUTION_FAILED") from error

    def _claim(self, account_id: UUID, job_id: UUID) -> ImageGenerationJob:
        with self._sessions() as session, session.begin():
            job = session.scalar(
                select(ImageGenerationJob).where(
                    ImageGenerationJob.account_id == account_id,
                    ImageGenerationJob.id == job_id,
                )
            )
            if job is None:
                raise ImageExecutionError("IMAGE_JOB_NOT_FOUND")
            if job.status == "SUCCEEDED":
                return job
            if job.status not in {"QUEUED", "FAILED"}:
                raise ImageExecutionError("IMAGE_JOB_STATE_INVALID")
            job.status = "PROCESSING"
            job.failure_code = None
            session.flush()
            session.expunge(job)
            return job

    def _generate_with_retry(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        last_error: ImageGenerationError | None = None
        for _attempt in range(2):
            try:
                return self._provider.generate(request)
            except ImageGenerationError as error:
                last_error = error
                if error.code not in {
                    "AI_IMAGE_PROVIDER_UNAVAILABLE",
                    "AI_IMAGE_PROVIDER_TIMEOUT",
                }:
                    break
        code = last_error.code if last_error is not None else "AI_IMAGE_PROVIDER_UNAVAILABLE"
        raise ImageExecutionError(code)

    def _materialize(self, result: ImageGenerationResult) -> bytes:
        if result.base64_data is not None:
            try:
                body = b64decode(result.base64_data, validate=True)
            except (Base64Error, ValueError) as error:
                raise ImageExecutionError("AI_IMAGE_BASE64_INVALID") from error
        elif result.remote_url is not None:
            body = self._fetcher.fetch(
                url=result.remote_url,
                timeout_seconds=REMOTE_FETCH_TIMEOUT_SECONDS,
                max_bytes=MAX_GENERATED_IMAGE_BYTES,
            )
        else:
            raise ImageExecutionError("AI_IMAGE_RESPONSE_INVALID")
        if len(body) > MAX_GENERATED_IMAGE_BYTES:
            raise ImageExecutionError("AI_IMAGE_RESULT_TOO_LARGE")
        if not body.startswith(PNG_SIGNATURE):
            raise ImageExecutionError("AI_IMAGE_RESULT_FORMAT_INVALID")
        return body

    def _put_or_verify(self, object_key: str, body: bytes, checksum: str) -> None:
        try:
            self._storage.put_immutable(
                object_key=object_key,
                body=body,
                content_type="image/png",
                checksum_sha256_base64=checksum,
                if_none_match="*",
            )
        except ObjectAlreadyExists:
            metadata = self._storage.head(object_key=object_key)
            if (
                metadata.byte_size != len(body)
                or metadata.content_type != "image/png"
                or metadata.checksum_sha256_base64 != checksum
            ):
                raise ImageExecutionError("AI_IMAGE_STORAGE_CONFLICT") from None

    def _complete(
        self,
        account_id: UUID,
        job: ImageGenerationJob,
        materialized: list[tuple[bytes, str, str]],
        request_id: str,
    ) -> tuple[GeneratedImageAssetView, ...]:
        with self._sessions() as session, session.begin():
            current = session.scalar(
                select(ImageGenerationJob).where(
                    ImageGenerationJob.account_id == account_id,
                    ImageGenerationJob.id == job.id,
                )
            )
            if current is None:
                raise ImageExecutionError("IMAGE_JOB_NOT_FOUND")
            existing = session.scalars(
                select(GeneratedImageAsset)
                .where(
                    GeneratedImageAsset.account_id == account_id,
                    GeneratedImageAsset.generation_job_id == job.id,
                )
                .order_by(GeneratedImageAsset.version)
            ).all()
            if existing:
                if current.status != "SUCCEEDED":
                    raise ImageExecutionError("IMAGE_JOB_ASSET_STATE_CONFLICT")
                return tuple(_asset_view(asset) for asset in existing)
            assets: list[GeneratedImageAsset] = []
            for version, (body, digest, _checksum) in enumerate(materialized, start=1):
                width_px, height_px = _png_dimensions(body)
                findings = _quality_findings(
                    image_type=job.image_type,
                    width_px=width_px,
                    height_px=height_px,
                )
                asset = GeneratedImageAsset(
                    organization_id=self._organization_id,
                    account_id=account_id,
                    generation_job_id=job.id,
                    version=version,
                    object_key=generated_image_object_key(
                        organization_id=self._organization_id,
                        job_id=job.id,
                        sha256_hex=digest,
                        output_format=job.output_format,
                    ),
                    sha256_hex=digest,
                    content_type="image/png",
                    byte_size=len(body),
                    width_px=width_px,
                    height_px=height_px,
                    provider_response_digest=digest,
                    quality_findings_json=findings,
                    status="GENERATED",
                    row_version=1,
                )
                session.add(asset)
                assets.append(asset)
            current.status = "SUCCEEDED"
            current.failure_code = None
            session.flush()
            self._audit.append(
                session,
                AuditEventDraft(
                    actor_id=account_id,
                    action="image_generation.job_succeeded",
                    entity_type="image_generation_job",
                    entity_id=str(job.id),
                    request_id=request_id,
                    before={"status": "PROCESSING"},
                    after={"status": "SUCCEEDED", "asset_count": len(assets)},
                    context={
                        "provider_profile": job.provider_profile,
                        "provider_model": job.provider_model,
                        "external_call": True,
                    },
                ),
            )
            return tuple(_asset_view(asset) for asset in assets)

    def _fail(self, account_id: UUID, job_id: UUID, code: str) -> None:
        with self._sessions() as session, session.begin():
            job = session.scalar(
                select(ImageGenerationJob).where(
                    ImageGenerationJob.account_id == account_id,
                    ImageGenerationJob.id == job_id,
                )
            )
            if job is not None and job.status != "SUCCEEDED":
                job.status = "FAILED"
                job.failure_code = code

    def _list_assets(self, account_id: UUID, job_id: UUID) -> tuple[GeneratedImageAssetView, ...]:
        with self._sessions() as session:
            assets = session.scalars(
                select(GeneratedImageAsset)
                .where(
                    GeneratedImageAsset.account_id == account_id,
                    GeneratedImageAsset.generation_job_id == job_id,
                )
                .order_by(GeneratedImageAsset.version)
            ).all()
            return tuple(_asset_view(asset) for asset in assets)


def _asset_view(asset: GeneratedImageAsset) -> GeneratedImageAssetView:
    return GeneratedImageAssetView(
        id=asset.id,
        generation_job_id=asset.generation_job_id,
        version=asset.version,
        object_key=asset.object_key,
        sha256_hex=asset.sha256_hex,
        content_type=asset.content_type,
        byte_size=asset.byte_size,
        status=asset.status,
        row_version=asset.row_version,
    )


def _png_dimensions(body: bytes) -> tuple[int, int]:
    if len(body) < 24 or not body.startswith(PNG_SIGNATURE):
        raise ImageExecutionError("AI_IMAGE_RESULT_FORMAT_INVALID")
    width, height = unpack(">II", body[16:24])
    if width < 1 or height < 1:
        raise ImageExecutionError("AI_IMAGE_DIMENSIONS_INVALID")
    return width, height


def _quality_findings(*, image_type: str, width_px: int, height_px: int) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    if width_px < 1000 or height_px < 1000:
        findings.append(
            {
                "code": "IMAGE_RESOLUTION_TOO_LOW",
                "severity": "BLOCKING",
                "message": "图片长宽均不得低于 1000 像素",
            }
        )
    if image_type == "MAIN" and width_px != height_px:
        findings.append(
            {
                "code": "IMAGE_MAIN_NOT_SQUARE",
                "severity": "BLOCKING",
                "message": "主图必须为正方形",
            }
        )
    return findings


def _validate_public_https_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ImageExecutionError("AI_IMAGE_RESULT_URL_REJECTED")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or 443)}
    except OSError as error:
        raise ImageExecutionError("AI_IMAGE_RESULT_URL_REJECTED") from error
    if not addresses:
        raise ImageExecutionError("AI_IMAGE_RESULT_URL_REJECTED")
    for value in addresses:
        address = ip_address(value)
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
        ):
            raise ImageExecutionError("AI_IMAGE_RESULT_URL_REJECTED")
