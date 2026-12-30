# Backend image for hosting (Render). The local setup does not use this file.
FROM python:3.12-slim

# git clones repositories; Node runs the MCP filesystem server.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git nodejs npm \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @modelcontextprotocol/server-filesystem@2026.1.14

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend backend
COPY sandbox sandbox

# Cloned repositories live outside /app, so that pytest does not pick up
# CodeCrew's own settings while testing them.
ENV SANDBOX_MODE=local \
    WORKSPACE_ROOT=/tmp/codecrew \
    MAX_ACTIVE_RUNS=1 \
    GIT_TERMINAL_PROMPT=0 \
    PYTHONUNBUFFERED=1

CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]