# Parameterized Dockerfile for VITRINE Live-Data MCP Servers (catalog | promise | commerce)
# Built from Src/ context so MCP servers share backend.app.gcp.store + CommitmentGate + infra/bootstrap/seed_data.
FROM python:3.12-slim

ARG MCP_SERVICE=catalog
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    MCP_SERVICE=${MCP_SERVICE} \
    PYTHONPATH=/app:/app/agents/src:/app/agents/cloud_run_host

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY mcp-servers/requirements.cloud.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend /app/backend
COPY infra /app/infra
COPY shared /app/shared
COPY mcp-servers/${MCP_SERVICE} /app/mcp-servers/${MCP_SERVICE}

# Remove local .env inside container so Cloud Run --set-env-vars is authoritative
RUN rm -f /app/mcp-servers/${MCP_SERVICE}/.env /app/backend/.env

EXPOSE 8080

CMD sh -c "python -u /app/mcp-servers/${MCP_SERVICE}/main.py"
