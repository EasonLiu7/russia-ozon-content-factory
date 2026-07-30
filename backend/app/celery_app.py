from celery import Celery  # type: ignore[import-untyped]
from kombu import Exchange, Queue  # type: ignore[import-untyped]

from app.core.config import get_settings
from app.model_registry import register_models


register_models()
settings = get_settings()

celery_app = Celery(
    "ozon_content_factory",
    broker=settings.redis_url,
    include=[
        "app.modules.imports.tasks",
        "app.modules.image_generation.tasks",
        "app.modules.operations.tasks",
    ],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    enable_utc=True,
    timezone="UTC",
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=settings.import_task_soft_time_limit_seconds,
    task_time_limit=settings.import_task_time_limit_seconds,
    task_default_queue="imports",
    task_queues=(
        Queue("imports", Exchange("imports"), routing_key="imports"),
        Queue("ai-images", Exchange("ai-images"), routing_key="ai-images"),
        Queue(
            "platform-sync",
            Exchange("platform-sync"),
            routing_key="platform-sync",
        ),
    ),
    task_routes={
        "imports.run_job": {"queue": "imports"},
        "imports.dispatch_outbox": {"queue": "imports"},
        "image_generation.run_job": {"queue": "ai-images"},
        "operations.sync_ozon_catalog": {"queue": "platform-sync"},
        "operations.sync_ozon_commerce": {"queue": "platform-sync"},
        "operations.sync_ozon_fulfillment": {"queue": "platform-sync"},
        "operations.sync_ozon_finance": {"queue": "platform-sync"},
    },
    beat_schedule={
        "dispatch-import-outbox": {
            "task": "imports.dispatch_outbox",
            "schedule": 15.0,
        }
    },
)
