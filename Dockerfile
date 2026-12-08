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
    UV_SYSTEM_PYTHON=1 \
    IRECEPTIONIST_FRONTEND_DIR=/app/sarvam-ui/dist

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .

COPY configs ./configs
COPY migrations ./migrations
COPY scripts ./scripts
COPY --from=frontend-builder /frontend/dist ./sarvam-ui/dist

RUN groupadd --system appgroup && useradd --system --gid appgroup --create-home appuser \
    && mkdir -p /app/data /app/secrets/google_oauth \
    && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/livez')"

CMD ["sh", "-c", "exec uvicorn ireceptionist.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
