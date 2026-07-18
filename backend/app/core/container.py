from dataclasses import dataclass

from redis import Redis
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import create_engine_from_settings, create_session_factory


@dataclass(slots=True)
class AppContainer:
    settings: Settings
    session_factory: sessionmaker[Session]
    redis_client: Redis


def build_container(settings: Settings) -> AppContainer:
    engine = create_engine_from_settings(settings)
    return AppContainer(
        settings=settings,
        session_factory=create_session_factory(engine),
        redis_client=Redis.from_url(settings.redis_url, decode_responses=True),
    )
