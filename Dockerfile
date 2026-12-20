FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app


ENV PATH="/app/.venv/bin:$PATH"

ENV UV_LINK_MODE=copy

ENV UV_COMPILE_BYTECODE=1

COPY pyproject.toml uv.lock ./

RUN uv sync --frozen --no-install-project

COPY src/ ./src/
COPY tests/ ./tests/
COPY data/ ./data/
COPY docs/ ./docs/


RUN uv sync --frozen


CMD ["python", "-m", "pytest", "-q"]