"""Deploy the VITRINE ADK Multi-Agent Pipeline to Vertex AI Agent Engine (`commerceagentathonproj`).

Usage:
    python deploy.py            # create new Agent Engine deployment and print resource name
    python deploy.py <res_name> # update existing Agent Engine deployment

Architecture:
- Hosted regionally in `us-central1` on Vertex AI Agent Engine (`AdkApp(agent=root_agent)`)
- GenAI inference calls `gemini-3.5-flash-lite` on Vertex AI `global` endpoint (`GENAI_LOCATION=global`)
- Calls live Cloud Run MCP servers (`vitrine-mcp-catalog`, `vitrine-mcp-promise`, `vitrine-mcp-commerce`)
- Runs under `vitrine-agent-sa@commerceagentathonproj.iam.gserviceaccount.com`
"""

import os
import sys
import tarfile
from pathlib import Path

# 1. Force cloud MCP URLs & project BEFORE importing vitrine_agents so pickled MCPToolsets capture live HTTPS URLs
PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "commerceagentathonproj")
AGENT_ENGINE_REGION = os.environ.get("GCP_REGION", "us-central1")
PROJECT_NUMBER = os.environ.get("GCP_PROJECT_NUMBER", "505809553283")

os.environ["VITRINE_DEPLOY_CLOUD"] = "1"
os.environ["GOOGLE_CLOUD_PROJECT"] = PROJECT_ID
os.environ["GCP_PROJECT_ID"] = PROJECT_ID
os.environ["GCP_REGION"] = AGENT_ENGINE_REGION
os.environ["GENAI_LOCATION"] = "global"
os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "true"
os.environ["GOOGLE_API_USE_CLIENT_CERTIFICATE"] = "false"
os.environ["BQ_DATASET"] = "vitrine_commerce"
os.environ["FIRESTORE_DATABASE"] = "(default)"
os.environ["MODEL_REASONING"] = "gemini-3.5-flash-lite"
os.environ["MODEL_FAST"] = "gemini-3.5-flash-lite"
os.environ["STAGING_BUCKET"] = f"gs://{PROJECT_ID}-staging-agents"
os.environ["SERVICE_ACCOUNT"] = f"vitrine-agent-sa@{PROJECT_ID}.iam.gserviceaccount.com"
os.environ["MCP_CATALOG_URL"] = f"https://vitrine-mcp-catalog-{PROJECT_NUMBER}.{AGENT_ENGINE_REGION}.run.app/mcp"
os.environ["MCP_PROMISE_URL"] = f"https://vitrine-mcp-promise-{PROJECT_NUMBER}.{AGENT_ENGINE_REGION}.run.app/mcp"
os.environ["MCP_COMMERCE_URL"] = f"https://vitrine-mcp-commerce-{PROJECT_NUMBER}.{AGENT_ENGINE_REGION}.run.app/mcp"

# Add paths
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))
sys.path.insert(0, str(root_dir / "agents" / "src"))

from vitrine_agents import config
from vitrine_agents.transaction.agent import root_agent

# Monkey-patch tarfile.TarFile.add so Windows paths convert cleanly and `.env` / caches are NEVER uploaded
_original_tar_add = tarfile.TarFile.add


def _safe_tar_add(self, name, arcname=None, recursive=True, *, filter=None):
    if arcname is None:
        arcname = Path(name).name

    def _clean_filter(tarinfo):
        base = os.path.basename(tarinfo.name)
        if base in {"__pycache__", ".adk", "session.db", ".env", ".env.local"} or base.endswith((".pyc", ".pyo")):
            return None
        return tarinfo

    return _original_tar_add(
        self,
        name,
        arcname=arcname,
        recursive=recursive,
        filter=_clean_filter if filter is None else filter,
    )


tarfile.TarFile.add = _safe_tar_add

REQUIREMENTS = [
    "google-adk==2.11.0",
    "google-genai==2.29.0",
    "google-cloud-aiplatform[adk,agent_engines]==2.4.0",
    "google-cloud-bigquery>=3.25.0",
    "google-cloud-firestore>=2.16.0",
    "pydantic==2.12.5",
    "python-dotenv>=1.0.0",
    "mcp==2.3.0",
    "httpx>=0.27.0",
    "cloudpickle==3.1.2",
]

RESERVED = {
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_LOCATION",
    "GOOGLE_GENAI_USE_VERTEXAI",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "PORT",
}

ENV_VARS = {
    k: str(v)
    for k, v in {
        "VITRINE_DEPLOY_CLOUD": "1",
        "GCP_PROJECT_ID": PROJECT_ID,
        "GCP_REGION": AGENT_ENGINE_REGION,
        "GENAI_LOCATION": "global",
        "GOOGLE_API_USE_CLIENT_CERTIFICATE": "false",
        "BQ_DATASET": config.DATASET,
        "FIRESTORE_DATABASE": "(default)",
        "MODEL_REASONING": config.MODEL_REASONING,
        "MODEL_FAST": config.MODEL_FAST,
        "MCP_CATALOG_URL": config.MCP_CATALOG_URL,
        "MCP_PROMISE_URL": config.MCP_PROMISE_URL,
        "MCP_COMMERCE_URL": config.MCP_COMMERCE_URL,
        "AUTONOMY_DISCOUNT_CAP_PCT": "15.0",
        "AUTONOMY_MARGIN_FLOOR_PCT": "18.0",
        "AUTONOMY_MAX_ORDER_VALUE_USD": "250.0",
        "MAX_TRANSACTION_TURNS": "5",
        "ENABLE_TRACING": "true",
    }.items()
    if k not in RESERVED and v is not None and str(v) != ""
}


def main() -> None:
    print("=" * 72)
    print("VITRINE ADK Vertex AI Agent Engine Deployment")
    print(f"Project        : {PROJECT_ID}")
    print(f"Engine Region  : {AGENT_ENGINE_REGION} | GenAI Endpoint: global ({config.MODEL_REASONING})")
    print(f"Staging Bucket : {config.STAGING_BUCKET}")
    print(f"Service Account: {config.SERVICE_ACCOUNT}")
    print(f"MCP Catalog    : {config.MCP_CATALOG_URL}")
    print(f"MCP Promise    : {config.MCP_PROMISE_URL}")
    print(f"MCP Commerce   : {config.MCP_COMMERCE_URL}")
    print("=" * 72)

    import vertexai
    from vertexai import agent_engines

    vertexai.init(
        project=PROJECT_ID,
        location=AGENT_ENGINE_REGION,
        staging_bucket=config.STAGING_BUCKET,
    )

    app = agent_engines.AdkApp(
        agent=root_agent,
        enable_tracing=True,
    )

    pkg_path = root_dir / "agents" / "src" / "vitrine_agents"
    kwargs = {
        "agent_engine": app,
        "requirements": REQUIREMENTS,
        "extra_packages": [str(pkg_path)],
        "display_name": "vitrine-transaction-agents",
        "description": "VITRINE Moment Commerce Multi-Agent Supervisor (ADK SequentialAgent + Live Cloud Run MCPs)",
        "env_vars": ENV_VARS,
        "service_account": config.SERVICE_ACCOUNT,
        "min_instances": 0,
        "max_instances": 3,
    }

    if len(sys.argv) > 1 and sys.argv[1].startswith("projects/"):
        res_name = sys.argv[1]
        print(f"Updating existing Agent Engine deployment: {res_name}...")
        remote_app = agent_engines.get(res_name)
        remote_app.update(**kwargs)
        print(f"Update complete: {res_name}")
    else:
        print("Creating new Vertex AI Agent Engine deployment (typically 3-6 minutes)...")
        remote_app = agent_engines.create(**kwargs)
        print("\n" + "=" * 72)
        print(f"AGENT_ENGINE_RESOURCE_NAME={remote_app.resource_name}")
        print("=" * 72)


if __name__ == "__main__":
    main()
