# GCG Genesis v0.9.0 container image: backend API + optional worker (same image).
# Build from the repository root:
#   docker build -f deploy/Dockerfile -t gcg-genesis:0.9.0 .

FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra worker
COPY backend/ ./
ENV PATH="/app/backend/.venv/bin:${PATH}"
RUN mkdir -p /var/lib/genesis/artifacts
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]

FROM backend AS worker
# The worker runs the same code and image with a different command.
CMD ["python", "-m", "app.worker.worker"]

FROM backend AS api

FROM caddy:2.8-alpine AS gateway
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend-build /build/frontend/dist /srv/genesis
