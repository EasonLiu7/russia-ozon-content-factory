from app.celery_app import celery_app


def test_ai_image_tasks_use_an_isolated_queue_and_are_explicitly_included() -> None:
    assert "app.modules.image_generation.tasks" in celery_app.conf.include
    assert celery_app.conf.task_routes["image_generation.run_job"] == {"queue": "ai-images"}
    assert {queue.name for queue in celery_app.conf.task_queues} == {
        "imports",
        "ai-images",
        "platform-sync",
    }
    image_queue = celery_app.amqp.queues["ai-images"]
    assert image_queue.exchange.name == "ai-images"
    assert image_queue.routing_key == "ai-images"
