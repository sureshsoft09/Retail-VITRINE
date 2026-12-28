# Cloud Run ADK Multi-Agent Server (vitrine-adk-agents)
# Exposes both interactive ADK Web UI (/) and programmatic /apps/transaction/... + /run API
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    GOOGLE_GENAI_USE_VERTEXAI=true \
    GOOGLE_CLOUD_LOCATION=global \
    GOOGLE_API_USE_CLIENT_CERTIFICATE=false \
    PYTHONPATH=/app:/app/agents/src

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY agents/requirements.cloud.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY agents /app/agents
COPY shared /app/shared

# Remove local .env so Cloud Run --set-env-vars controls live MCP URLs & project ID
RUN rm -f /app/agents/src/vitrine_agents/transaction/.env

EXPOSE 8080

CMD sh -c "adk web /app/agents/src/vitrine_agents --host 0.0.0.0 --port ${PORT:-8080}"
