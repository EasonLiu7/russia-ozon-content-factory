from typing import Any

from app.core.config import Settings
from app.core.database import create_engine_from_settings


def test_application_engine_explicitly_uses_read_committed(
    monkeypatch: Any,
) -> None:
    recorded: dict[str, object] = {}

    def recording_create_engine(url: str, **kwargs: object) -> object:
        recorded["url"] = url
        recorded.update(kwargs)
        return object()

    monkeypatch.setattr("app.core.database.create_engine", recording_create_engine)
    settings = Settings(_env_file=None)

    engine = create_engine_from_settings(settings)

    assert engine is not None
    assert recorded == {
        "url": settings.database_url,
        "pool_pre_ping": True,
        "isolation_level": "READ COMMITTED",
    }
