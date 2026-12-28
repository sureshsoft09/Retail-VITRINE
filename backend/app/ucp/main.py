"""vitrine-ucp — Conformant UCP 2026-08-25 + AP2 Merchant Gateway (4 Transports).

Standardized Region: us-central1
Exposes:
  - GET  /.well-known/ucp             (BusinessSchema validated, 4 transports: rest/mcp/a2a/embedded + EC P-256 JWKs)
  - GET  /.well-known/agent-card.json (A2A Agent Card)
  - POST /mcp                         (JSON-RPC 2.0: search_catalog, lookup_catalog, create_checkout, get_checkout, complete_checkout)
  - GET  /schemas/{slug}.json         (JSON Schemas for com.cognizant.vitrine.* vendor extensions)
  - REST /ucp/v1/* + backward-compatible /ucp/* endpoints
"""

from pathlib import Path
import os
import sys
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

_backend_env = Path(__file__).resolve().parent.parent.parent / ".env"
if _backend_env.exists():
    load_dotenv(dotenv_path=_backend_env, override=False)

_cr_host_path = str(Path(__file__).resolve().parent.parent.parent.parent / "agents" / "cloud_run_host")
if _cr_host_path not in sys.path:
    sys.path.insert(0, _cr_host_path)

from backend.app.ucp.config import ucp_settings
from backend.app.ucp.protocol import UCP_VERSION, vitrine_ucp_protocol
from backend.app.core.services.transaction_engine import transaction_engine
from backend.app.gcp.bq import bq_client

app = FastAPI(
    title="vitrine-ucp",
    version=UCP_VERSION,
    description="VITRINE Conformant UCP 2026-08-25 + AP2 Merchant Gateway (REST, MCP, A2A, Embedded).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class UCPDiscoverRequest(BaseModel):
    query: str = ""
    vertical_id: Optional[str] = None
    destination_pincode: str = "98101"
    max_price: Optional[float] = None


class UCPNegotiateRequest(BaseModel):
    txn_id: str
    buyer_agent_id: str
    sku: str
    target_delivery_date: str = "Tomorrow 4:00 PM"
    target_discount_pct: float = 5.0
    destination_pincode: str = "98101"
    ap2_mandate: Dict[str, Any] = Field(default_factory=dict)


class UCPAcceptRequest(BaseModel):
    txn_id: str
    buyer_agent_id: str
    offer_id: str
    ap2_mandate: Dict[str, Any] = Field(default_factory=dict)
    sku: Optional[str] = None
    quantity: Optional[int] = 1
    unit_price: Optional[float] = None
    currency: Optional[str] = "USD"
    fulfilment_node_id: Optional[str] = "DC-NORTH"
    carrier_id: Optional[str] = "FedEx-Express"


@app.get("/healthz")
@app.get("/health")
@app.get("/")
def healthz():
    return {
        "status": "ok",
        "service": "vitrine-ucp",
        "ucp_version": UCP_VERSION,
        "transports": ["rest", "mcp", "a2a", "embedded"],
        "region": ucp_settings.GCP_REGION,
    }


@app.get("/.well-known/ucp")
def ucp_discovery(request: Request):
    """Official UCP 2026-08-25 Discovery Profile validated by ucp_sdk.BusinessSchema."""
    base = str(request.base_url).rstrip("/")
    return vitrine_ucp_protocol.build_discovery_profile(request_base_url=base)


@app.get("/.well-known/agent-card.json")
def a2a_agent_card(request: Request):
    """Official A2A Agent Discovery Card (transport: a2a)."""
    base = str(request.base_url).rstrip("/")
    return vitrine_ucp_protocol.build_a2a_agent_card(request_base_url=base)


@app.get("/schemas/{slug}.json")
def vitrine_extension_schema(slug: str):
    """Serves JSON Schema metadata for com.cognizant.vitrine.* UCP vendor extensions."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"VITRINE UCP Extension: {slug}",
        "ucp_version": UCP_VERSION,
        "authority": "com.cognizant.vitrine",
        "type": "object",
        "properties": {
            "verified": {"type": "boolean"},
            "evaluation_id": {"type": "string"},
            "evidence_hash": {"type": "string"},
        },
    }


@app.get("/terms")
def terms_of_service():
    return {
        "merchant": "VITRINE Autonomous Commerce",
        "policy": "Every commercial commitment is validated by VITRINE's deterministic 12-condition gate and sealed in a SHA-256 immutable audit ledger.",
    }


@app.post("/mcp")
def ucp_mcp_jsonrpc(
    body: Dict[str, Any],
    request: Request,
    ucp_agent: Optional[str] = Header(default=None, alias="UCP-Agent"),
):
    """Official UCP MCP JSON-RPC 2.0 endpoint (search_catalog, lookup_catalog, create_checkout, get_checkout, complete_checkout)."""
    base = str(request.base_url).rstrip("/")
    return vitrine_ucp_protocol.handle_mcp_rpc(
        body=body,
        ucp_agent_header=ucp_agent,
        request_base_url=base,
    )


# ------------------------------------------------------------------
# REST Transport (/ucp/v1/*) & Backward-Compatible Endpoints
# ------------------------------------------------------------------
@app.post("/ucp/v1/catalog/search")
@app.post("/ucp/discover")
def ucp_discover(req: UCPDiscoverRequest):
    matches = bq_client.search_catalogue(
        query=req.query, mode="enriched", vertical_id=req.vertical_id, max_price=req.max_price
    )
    return {
        "ucp": {"version": UCP_VERSION, "capabilities": ["dev.ucp.shopping.catalog.search"]},
        "status": "SUCCESS",
        "matches_count": len(matches),
        "candidates": matches,
    }


@app.post("/ucp/v1/negotiate")
@app.post("/ucp/negotiate")
def ucp_negotiate(req: UCPNegotiateRequest):
    res = transaction_engine.execute_transaction(
        txn_id=req.txn_id,
        buyer_agent_id=req.buyer_agent_id,
        sku=req.sku,
        dest_pincode=req.destination_pincode,
        requested_discount_pct=req.target_discount_pct,
        ap2_mandate=req.ap2_mandate,
        input_mode="ucp_rest",
    )
    return {
        "ucp": {"version": UCP_VERSION, "capabilities": ["dev.ucp.shopping.checkout", "com.cognizant.vitrine.promise_gate"]},
        **res.model_dump(),
    }


@app.post("/ucp/v1/checkout/{checkout_id}/complete")
@app.post("/ucp/offer/{offer_id}/accept")
def ucp_accept_offer(offer_id: str, req: UCPAcceptRequest):
    if not req.ap2_mandate.get("signature_valid", False):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid AP2 mandate signature.")
    record = bq_client.append_commitment({
        "txn_id": req.txn_id,
        "sku": req.sku or "SKU-4830-SILK-SHIRT",
        "quantity": int(req.quantity or 1),
        "unit_price": float(req.unit_price or 128.25),
        "currency": req.currency or "USD",
        "fulfilment_node_id": req.fulfilment_node_id or "DC-NORTH",
        "carrier_id": req.carrier_id or "FedEx-Express",
        "mandate_id": req.ap2_mandate.get("mandate_id", "mandate-accepted"),
        "buyer_agent_id": req.buyer_agent_id,
    })
    return {
        "ucp": {"version": UCP_VERSION, "capabilities": ["dev.ucp.common.payment.ap2_mandate", "com.cognizant.vitrine.commitment_proof"]},
        "status": "COMMITTED",
        "offer_id": offer_id,
        "commitment_record": record,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=ucp_settings.PORT)
