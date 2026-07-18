FROM ghcr.io/astral-sh/uv:0.11.29-python3.12-bookworm-slim AS base

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app

EXPOSE 8000

FROM base AS test

RUN uv sync --frozen

FROM base AS production

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
