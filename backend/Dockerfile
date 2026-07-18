FROM python:3.12.11-slim-bookworm AS base

COPY --from=ghcr.io/astral-sh/uv:0.11.29 /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations

EXPOSE 8000

FROM base AS test

RUN uv sync --frozen

COPY tests ./tests
COPY Dockerfile ./Dockerfile

FROM base AS production

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
