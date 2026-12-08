# syntax=docker/dockerfile:1

FROM node:22-alpine AS frontend-builder

WORKDIR /frontend

COPY sarvam-ui/package.json sarvam-ui/package-lock.json ./
RUN npm ci

COPY sarvam-ui/ ./
RUN npm run build


FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    IRECEPTIONIST_FRONTEND_DIR=/app/sarvam-ui/dist

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable --no-cache

COPY configs ./configs
COPY migrations ./migrations
COPY --from=frontend-builder /frontend/dist ./sarvam-ui/dist

RUN groupadd --system appgroup && useradd --system --gid appgroup --create-home appuser \
    && install -d -o appuser -g appgroup /app/data /app/secrets/google_oauth

RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        libssl3t64 openssl openssl-provider-legacy libzstd1 \
    && rm -rf /var/lib/apt/lists/*

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=4)"

CMD ["uvicorn", "ireceptionist.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
