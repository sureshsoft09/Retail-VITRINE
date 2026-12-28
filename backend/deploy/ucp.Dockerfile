FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    GOOGLE_CLOUD_LOCATION=global \
    GOOGLE_GENAI_USE_VERTEXAI=true \
    GOOGLE_API_USE_CLIENT_CERTIFICATE=false \
    PYTHONPATH=/app:/app/agents/src:/app/agents/cloud_run_host

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY backend/app/ucp/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend /app/backend
COPY agents /app/agents
COPY shared /app/shared
COPY infra /app/infra

RUN rm -f /app/backend/.env /app/backend/app/ucp/.env /app/agents/src/vitrine_agents/transaction/.env

EXPOSE 8080

CMD exec uvicorn backend.app.ucp.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips="*"
