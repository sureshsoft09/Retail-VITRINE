"""Environment-driven settings for VITRINE ADK agents.

Enterprise ADK configuration pattern:
- override=True ensures .env values take precedence over stale shell variables
- Location standardized on us-central1
- Gemini 2.5 Pro for deep reasoning (Critic, Strategist, Trust)
- Gemini 2.5 Flash for high-throughput candidate evaluation (Promise, Negotiator)
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Search for .env files with hierarchical precedence:
# 1. Base repository root (Src/.env)
# 2. Agents root (agents/.env)
# 3. Transaction agent specific .env (agents/src/vitrine_agents/transaction/.env) [Highest priority]
_file_path = Path(__file__).resolve()
_transaction_env = _file_path.parent / "transaction" / ".env"
_agents_root = _file_path.parent.parent.parent
_repo_root = _agents_root.parent

if os.environ.get("VITRINE_DEPLOY_CLOUD") != "1":
    for _candidate in [_repo_root / ".env", _agents_root / ".env", _transaction_env]:
        if _candidate.exists():
            load_dotenv(dotenv_path=_candidate, override=True)

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", os.environ.get("GCP_PROJECT_ID", "commerceagentathonproj"))
# Vertex AI Agent Engine hosts regionally (us-central1) and reserves GOOGLE_CLOUD_LOCATION,
# while Gemini 3.5 Flash Lite runs on Vertex AI's `global` endpoint via GENAI_LOCATION.
GENAI_LOCATION = os.environ.get("GENAI_LOCATION", "global")
LOCATION = GENAI_LOCATION
GCP_REGION = os.environ.get("GCP_REGION", "us-central1")
DATASET = os.environ.get("BQ_DATASET", os.environ.get("BQ_DATASET_CATALOG", "vitrine_commerce"))
STAGING_BUCKET = os.environ.get("STAGING_BUCKET", f"gs://{PROJECT}-staging-agents")
SERVICE_ACCOUNT = os.environ.get(
    "SERVICE_ACCOUNT",
    f"vitrine-agent-sa@{PROJECT}.iam.gserviceaccount.com",
)
ENABLE_TRACING = os.environ.get("ENABLE_TRACING", "true").lower() == "true"

MCP_CATALOG_URL = os.environ.get(
    "MCP_CATALOG_URL",
    "https://vitrine-mcp-catalog-505809553283.us-central1.run.app/mcp",
)
MCP_PROMISE_URL = os.environ.get(
    "MCP_PROMISE_URL",
    "https://vitrine-mcp-promise-505809553283.us-central1.run.app/mcp",
)
MCP_COMMERCE_URL = os.environ.get(
    "MCP_COMMERCE_URL",
    "https://vitrine-mcp-commerce-505809553283.us-central1.run.app/mcp",
)

MODEL_REASONING = os.environ.get("MODEL_REASONING", os.environ.get("MODEL_PIN_PRIMARY", "gemini-3.5-flash-lite"))
MODEL_FAST = os.environ.get("MODEL_FAST", os.environ.get("MODEL_PIN_FAST", "gemini-3.5-flash-lite"))

# Ensure standard Google GenAI and Vertex AI environment variables are synchronized
os.environ["GOOGLE_CLOUD_PROJECT"] = PROJECT
os.environ["GCP_PROJECT_ID"] = PROJECT
os.environ["GOOGLE_CLOUD_LOCATION"] = GENAI_LOCATION
os.environ["GCP_REGION"] = GCP_REGION
os.environ.setdefault("GOOGLE_API_USE_CLIENT_CERTIFICATE", "false")
if not os.environ.get("GEMINI_API_KEY"):
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "true"

def describe() -> str:
    """One-line summary of resolved settings for startup logs."""
    return (
        f"project={PROJECT} location={LOCATION} dataset={DATASET} "
        f"models={MODEL_REASONING}/{MODEL_FAST}"
    )


# Shared ADK Gemini instances so all sub-agents reuse a single warm genai.Client
# connection pool & OAuth2 token AND pin `location="global"` even inside regional
# Vertex AI Agent Engine containers (`us-central1`) where GOOGLE_CLOUD_LOCATION is reserved.
from google.adk.models.google_llm import Gemini as _AdkGemini

_VERTEX_CLIENT_KWARGS = {
    "vertexai": True,
    "project": PROJECT,
    "location": GENAI_LOCATION,
}

SHARED_LLM_REASONING = _AdkGemini(model=MODEL_REASONING, client_kwargs=_VERTEX_CLIENT_KWARGS)
SHARED_LLM_FAST = (
    SHARED_LLM_REASONING
    if MODEL_FAST == MODEL_REASONING
    else _AdkGemini(model=MODEL_FAST, client_kwargs=_VERTEX_CLIENT_KWARGS)
)
