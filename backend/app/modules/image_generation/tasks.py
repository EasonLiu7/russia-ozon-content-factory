from uuid import UUID

from celery import shared_task  # type: ignore[import-untyped]

from app.core.config import get_settings
from app.core.container import build_container
from app.modules.image_generation.executor import ImageExecutionError, ImageJobExecutor
from app.modules.image_generation.provider import OpenAICompatibleImageProvider
from app.modules.tenancy.session_scope import tenant_session_factory


@shared_task(
    name="image_generation.run_job",
    autoretry_for=(),
    soft_time_limit=900,
    time_limit=960,
)  # type: ignore[misc]
def run_image_generation_job(
    organization_id: str,
    account_id: str,
    job_id: str,
) -> None:
    try:
        tenant_id = UUID(organization_id)
        owner_id = UUID(account_id)
        generation_job_id = UUID(job_id)
    except ValueError:
        return
    settings = get_settings()
    if not settings.ai_image_enabled:
        return
    container = build_container(settings)
    try:
        sessions = tenant_session_factory(container.session_factory, tenant_id)
        provider = OpenAICompatibleImageProvider(
            base_url=settings.ai_image_base_url,
            api_key=settings.ai_image_api_key.get_secret_value(),
            model=settings.ai_image_model,
            timeout_seconds=settings.ai_image_timeout_seconds,
        )
        executor = ImageJobExecutor(
            sessions,
            organization_id=tenant_id,
            enabled=settings.ai_image_enabled,
            provider=provider,
            storage=container.object_storage,
        )
        try:
            executor.execute(
                account_id=owner_id,
                job_id=generation_job_id,
                request_id=f"celery:image:{generation_job_id}",
            )
        except ImageExecutionError:
            return
    finally:
        container.close()
