"""Configuration for vitrine-ucp service."""

import os
from pathlib import Path
from pydantic_settings import BaseSettings

_env_path = Path(__file__).resolve().parent / ".env"

class UCPSettings(BaseSettings):
    GCP_PROJECT_ID: str = os.getenv("GCP_PROJECT_ID", "commerceagentathonproj")
    PROJECT_ID: str = os.getenv("PROJECT_ID", "commerceagentathonproj")
    GCP_REGION: str = os.getenv("GCP_REGION", "us-central1")
    AGENT_ENGINE_RESOURCE_NAME: str = os.getenv("AGENT_ENGINE_RESOURCE_NAME", "")
    AGENTS_HOST_URL: str = os.getenv("AGENTS_HOST_URL", "")
    BQ_DATASET_CATALOG: str = os.getenv("BQ_DATASET_CATALOG", "vitrine_commerce")
    BQ_DATASET_LEDGER: str = os.getenv("BQ_DATASET_LEDGER", "vitrine_commerce")
    FIRESTORE_DATABASE: str = os.getenv("FIRESTORE_DATABASE", "(default)")
    PORT: int = int(os.getenv("PORT", 8082))
    UCP_VERSION: str = os.getenv("UCP_VERSION", "2026-08-25")
    UCP_MERCHANT_NAME: str = os.getenv("UCP_MERCHANT_NAME", "VITRINE Autonomous Commerce")

    class Config:
        env_file = str(_env_path) if _env_path.exists() else None
        extra = "allow"

ucp_settings = UCPSettings()
