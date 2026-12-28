"""MCP Catalog Server (mcp-catalog) — Backed by Live Firestore + BigQuery (`vitrine_store`).

Standardized Region: us-central1 | Port: 8090
Zero hardcoded SKU dicts: serves all multi-category products (Apparel, Electronics,
Quick-Commerce Grocery) directly from Firestore `products_catalog` + BigQuery `vitrine_commerce`.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import HTTPException
from fastmcp import FastMCP
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

# Load local .env first so GCP_PROJECT_ID=commerceagentathonproj is active before store init
_ENV_FILE = Path(__file__).resolve().parent / ".env"
if _ENV_FILE.exists():
    load_dotenv(dotenv_path=_ENV_FILE, override=True)

# Ensure Src/ is on sys.path so MCP server shares the exact same Firestore/BigQuery store
_SRC_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from backend.app.gcp.bq import bq_client
from backend.app.gcp.store import vitrine_store

mcp = FastMCP("vitrine-catalog")


class SearchRequest(BaseModel):
    query: str = ""
    vertical_id: Optional[str] = None
    max_price: Optional[float] = None
    required_attributes: Optional[Dict[str, str]] = None
    min_confidence: float = 0.7
    mode: str = "enriched"


class GetSkuRequest(BaseModel):
    sku: str


class SubstitutesRequest(BaseModel):
    sku: str
    target_attributes: Optional[Dict[str, str]] = None


class UpdateAttributesRequest(BaseModel):
    sku: str
    attributes: Dict[str, Any]


def healthz() -> Dict[str, Any]:
    cov = vitrine_store.get_catalog_coverage_summary()
    return {
        "status": "ok",
        "server": "mcp-catalog",
        "project": vitrine_store.project_id,
        "region": os.getenv("GCP_REGION", "us-central1"),
        "firestore_connected": vitrine_store._get_fs() is not None,
        "bigquery_connected": bq_client._get_client() is not None,
        "data_source": "firestore_bigquery",
        "total_skus": cov["total_skus"],
        "enriched_skus": cov["enriched_skus"],
    }


def root_info() -> Dict[str, Any]:
    return {
        "service": "mcp-catalog",
        "framework": "FastMCP",
        "status": "ONLINE",
        "project": vitrine_store.project_id,
        "description": "VITRINE MCP Catalogue Service (Live Firestore + BigQuery)",
        "mcp_endpoint": "/mcp",
        "tools": ["catalog_search", "get_sku", "get_substitutes", "update_attributes"],
    }


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz_route(request: Request) -> Response:
    return JSONResponse(healthz())


@mcp.custom_route("/", methods=["GET"])
async def root_route(request: Request) -> Response:
    return JSONResponse(root_info())


@mcp.tool()
def catalog_search(
    query: Optional[str] = None,
    mode: str = "enriched",
    vertical_id: Optional[str] = None,
    max_price: Optional[float] = None,
    min_confidence: float = 0.7,
    required_attributes: Optional[Dict[str, str]] = None,
    x_agent_id: Optional[str] = None,
    req: Optional[SearchRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Searches live Firestore/BigQuery multi-category catalog matching structured & multimodal attributes."""
    if isinstance(query, SearchRequest):
        req = query
    if req is not None:
        q_str = req.query
        search_mode = req.mode
        v_id = req.vertical_id
        m_price = req.max_price
    else:
        q_str = query or ""
        search_mode = mode
        v_id = vertical_id
        m_price = max_price

    matches = bq_client.search_catalogue(
        query=q_str,
        mode=search_mode,
        vertical_id=v_id,
        max_price=m_price,
    )
    return {
        "status": "SUCCESS",
        "project": vitrine_store.project_id,
        "data_source": "firestore_bigquery:products_catalog",
        "mode_used": search_mode,
        "count": len(matches),
        "results": matches,
    }


@mcp.tool()
def get_sku(
    sku: Optional[str] = None,
    x_agent_id: Optional[str] = None,
    req: Optional[GetSkuRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Fetches complete SKU detail & provenance from Firestore `products_catalog`."""
    if isinstance(sku, GetSkuRequest):
        req = sku
    target_sku = req.sku if req is not None else sku
    product = vitrine_store.get_product(target_sku or "")
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU '{target_sku}' not found in live products_catalog.")
    inv_nodes = vitrine_store.list_inventory_nodes(product["sku"])
    return {
        "status": "SUCCESS",
        "data_source": "firestore:products_catalog",
        "sku_data": product,
        "inventory_nodes": inv_nodes,
    }


@mcp.tool()
def get_substitutes(
    sku: Optional[str] = None,
    target_attributes: Optional[Dict[str, str]] = None,
    x_agent_id: Optional[str] = None,
    req: Optional[SubstitutesRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Dynamically locates in-stock compliant substitute SKUs from live Firestore catalog & inventory."""
    if isinstance(sku, SubstitutesRequest):
        req = sku
    target_sku = req.sku if req is not None else sku
    product = vitrine_store.get_product(target_sku or "")
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU '{target_sku}' not found.")

    vertical_id = product.get("vertical_id", "apparel")
    category = product.get("category", "")
    candidates = [
        p for p in vitrine_store.list_products(vertical_id=vertical_id)
        if p["sku"] != product["sku"] and (p.get("category") == category or p.get("vertical_id") == vertical_id)
    ]

    ranked: List[Dict[str, Any]] = []
    for cand in candidates:
        inv_list = vitrine_store.list_inventory_nodes(cand["sku"])
        best_atp = 0
        best_node = "DC-NORTH"
        best_freshness = cand.get("shelf_life_days") or 30
        for row in inv_list:
            atp = max(0, int(row["on_hand"]) - int(row["reserved"]) - int(row["safety_stock"]))
            if atp > best_atp:
                best_atp = atp
                best_node = row["fulfilment_node_id"]
                if row.get("freshness_days_remaining") is not None:
                    best_freshness = int(row["freshness_days_remaining"])
        if best_atp <= 0:
            continue
        if vertical_id == "grocery_qcommerce" and best_freshness < 7:
            continue
        same_cat_bonus = 1 if cand.get("category") == category else 0
        ranked.append({
            **cand,
            "origin_node": best_node,
            "atp_units": best_atp,
            "freshness_days_remaining": best_freshness,
            "_rank": (same_cat_bonus, best_atp),
        })

    ranked.sort(key=lambda x: x["_rank"], reverse=True)
    for r in ranked:
        r.pop("_rank", None)

    return {
        "status": "SUCCESS",
        "data_source": "firestore:products_catalog+inventory_nodes",
        "original_sku": target_sku,
        "vertical_id": vertical_id,
        "substitute_count": len(ranked[:4]),
        "substitutes": ranked[:4],
    }


@mcp.tool()
def update_attributes(
    sku: Optional[str] = None,
    attributes: Optional[Dict[str, Any]] = None,
    x_agent_id: Optional[str] = None,
    req: Optional[UpdateAttributesRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Persists multimodal extracted attributes into live Firestore `products_catalog`."""
    if isinstance(sku, UpdateAttributesRequest):
        req = sku
    target_sku = req.sku if req is not None else sku
    target_attrs = req.attributes if req is not None else (attributes or {})

    agent_str = x_agent_id if isinstance(x_agent_id, str) else None
    if agent_str and "trust" in agent_str.lower():
        raise HTTPException(
            status_code=403,
            detail="Access Denied: Trust Analyst has zero catalog write permissions.",
        )

    product = vitrine_store.get_product(target_sku or "")
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU '{target_sku}' not found.")

    enriched = {**(product.get("enriched_attributes") or {}), **target_attrs}
    updated = vitrine_store.upsert_product({
        **product,
        "indexing_status": "ENRICHED",
        "enriched_attributes": enriched,
    })
    return {
        "status": "UPDATED",
        "sku": updated["sku"],
        "indexing_status": updated["indexing_status"],
        "attribute_count": len(updated["enriched_attributes"]),
    }


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8090))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
