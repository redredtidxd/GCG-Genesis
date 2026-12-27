# GCG Genesis v0.9.1 container image: backend API + built UI + optional worker.
# The API serves the built frontend on the same port (no domain or proxy required).
# Build from the repository root:
#   docker build -f deploy/Dockerfile -t gcg-genesis:0.9.1 .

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
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist
ENV PATH="/app/backend/.venv/bin:${PATH}"
ENV GENESIS_FRONTEND_DIR=/app/frontend/dist
RUN mkdir -p /var/lib/genesis/artifacts
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1"]

FROM backend AS worker
# The worker runs the same code and image with a different command.
CMD ["python", "-m", "app.worker.worker"]

FROM backend AS api
