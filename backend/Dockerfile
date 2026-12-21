FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_HTTP_TIMEOUT=300 \
    UV_CONCURRENT_DOWNLOADS=2

COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /uvx /bin/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    --index-strategy unsafe-best-match \
    torch numpy scipy pandas scikit-learn joblib

COPY pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --system \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    --index-strategy unsafe-best-match \
    .

COPY . .

EXPOSE 8000

# WEB_CONCURRENCY controls the number of Uvicorn worker processes. Each worker
# holds its own asyncpg connection pool, so keep:
#   WEB_CONCURRENCY * (DB_POOL_SIZE + DB_MAX_OVERFLOW) < PostgreSQL max_connections
# (default: 1 worker -> 10 + 20 = 30 connections).
CMD ["sh", "-c", "alembic upgrade head && python -m app.db_seed && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-1} --timeout-keep-alive 30"]
