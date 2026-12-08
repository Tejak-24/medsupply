# One container: builds the React frontend, then serves it and the FastAPI backend from the same origin.

# ---- stage 1: build the web app ----
FROM node:26-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- stage 2: run the API as an unprivileged user ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    STATIC_DIR=/app/frontend/dist ENABLE_RESET=true
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install -r backend/requirements.txt && useradd --create-home --uid 10001 appuser
COPY --chown=appuser:appuser backend/ ./backend/
COPY --from=web --chown=appuser:appuser /web/dist ./frontend/dist
USER appuser
WORKDIR /app/backend
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
