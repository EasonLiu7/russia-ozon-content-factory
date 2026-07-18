.PHONY: install test lint build up down

install:

\tcd backend && uv sync --frozen

\tcd frontend && npm ci

test:

\tcd backend && uv run pytest -q

\tcd frontend && npm test -- --run

lint:

\tcd backend && uv run ruff check . && uv run mypy app

\tcd frontend && npm run lint

build:

\tcd frontend && npm run build

up:

\tdocker compose up --build

down:

\tdocker compose down
