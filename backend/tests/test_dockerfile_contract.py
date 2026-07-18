from pathlib import Path


DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile"


def test_dockerfile_pins_python_and_uv_to_available_exact_images() -> None:
    content = DOCKERFILE.read_text(encoding="utf-8")

    assert "FROM python:3.12.11-slim-bookworm AS base" in content
    assert "COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /uvx /bin/" in content


def test_test_stage_contains_test_and_migration_inputs() -> None:
    content = DOCKERFILE.read_text(encoding="utf-8")
    test_stage = content.split("FROM base AS test", maxsplit=1)[1].split(
        "FROM base AS production", maxsplit=1
    )[0]

    assert "COPY tests ./tests" in test_stage
    assert "COPY Dockerfile ./Dockerfile" in test_stage
    assert "COPY migrations ./migrations" in content
    assert "COPY alembic.ini ./" in content
