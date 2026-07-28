from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.container import AppContainer
from app.main import create_app


def test_build_endpoint_exposes_only_public_build_identity() -> None:
    settings = Settings(
        _env_file=None,
        build_git_sha="1234567890abcdef1234567890abcdef12345678",
        build_version="0.3.0-p0-s02",
        build_channel="test",
    )
    app = create_app(
        settings=settings,
        container=AppContainer(
            settings=settings,
            session_factory=lambda: None,  # type: ignore[arg-type]
            redis_client=object(),  # type: ignore[arg-type]
        ),
    )

    with TestClient(app) as client:
        response = client.get("/api/v1/meta/build")

    assert response.status_code == 200
    assert response.json() == {
        "git_sha": "1234567890abcdef1234567890abcdef12345678",
        "version": "0.3.0-p0-s02",
        "channel": "test",
    }
    serialized = response.text.casefold()
    for forbidden in ("database_url", "s3_secret", "/opt/", "environment"):
        assert forbidden not in serialized
