from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.model_registry import register_models


@pytest.fixture()
def engine() -> Iterator[Engine]:
    register_models()
    value = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(value)
    try:
        yield value
    finally:
        Base.metadata.drop_all(value)
        value.dispose()


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as value:
        yield value

