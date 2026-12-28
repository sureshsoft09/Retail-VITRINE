"""MCP Promise Server (mcp-promise) — Backed by Live Firestore + BigQuery (`vitrine_store`).

Standardized Region: us-central1 | Port: 8091
Zero hardcoded stock, cutoffs, or transit tables: queries live `inventory_nodes`,
`carrier_sla_matrix`, `products_catalog`, and `merchant_config` and executes pure-math
ATP, Transit, and Return-Risk Margin calculators with auditable `computation_id`s.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import HTTPException
from fastmcp import FastMCP
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_ENV_FILE = Path(__file__).resolve().parent / ".env"
if _ENV_FILE.exists():
    load_dotenv(dotenv_path=_ENV_FILE, override=True)

_SRC_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from backend.app.core.calculators.atp import calculate_atp
from backend.app.core.calculators.margin import calculate_margin
from backend.app.core.calculators.transit import evaluate_transit_feasibility
from backend.app.gcp.store import vitrine_store

mcp = FastMCP("vitrine-promise")


class PromiseFanoutRequest(BaseModel):
    sku: str
    destination_pincode: str = "98101"
    target_delivery_date: str = "Tomorrow 4:00 PM"
    requested_qty: int = 1
    fit_confidence_score: Optional[float] = 0.91


class ComputeAtpRequest(BaseModel):
    sku: str
    node_id: str
    on_hand: Optional[int] = None
    reserved: Optional[int] = None
    safety_stock: Optional[int] = None
    requested_qty: int = 1


class ComputeTransitRequest(BaseModel):
    origin_node: str
    destination_pincode: str = "98101"
    max_transit_hours: float = 24.0


class CarrierCutoffRequest(BaseModel):
    carrier_id: Optional[str] = None
    node_id: str
    destination_pincode: str = "98101"
    order_time_utc: Optional[str] = None


def healthz() -> Dict[str, Any]:
    return {
        "status": "ok",
        "server": "mcp-promise",
        "project": vitrine_store.project_id,
        "region": os.getenv("GCP_REGION", "us-central1"),
        "firestore_connected": vitrine_store._get_fs() is not None,
        "data_source": "firestore_bigquery",
        "active_corridors": len(vitrine_store.list_carrier_slas()),
        "inventory_rows": len(vitrine_store.list_inventory_nodes()),
    }


def root_info() -> Dict[str, Any]:
    return {
        "service": "mcp-promise",
        "framework": "FastMCP",
        "status": "ONLINE",
        "project": vitrine_store.project_id,
        "description": "VITRINE MCP Promise & Delivery Feasibility Service (Live Firestore + Calculators)",
        "mcp_endpoint": "/mcp",
        "tools": ["promise_fanout", "compute_atp", "compute_transit", "get_carrier_cutoffs"],
    }


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz_route(request: Request) -> Response:
    return JSONResponse(healthz())


@mcp.custom_route("/", methods=["GET"])
async def root_route(request: Request) -> Response:
    return JSONResponse(root_info())


@mcp.tool()
def promise_fanout(
    sku: Optional[str] = None,
    destination_pincode: Optional[str] = None,
    target_delivery_date: Optional[str] = None,
    requested_qty: int = 1,
    fit_confidence_score: Optional[float] = 0.91,
    x_agent_id: Optional[str] = None,
    req: Optional[PromiseFanoutRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Evaluates all live fulfillment nodes for a SKU from Firestore `inventory_nodes` & `carrier_sla_matrix`."""
    if isinstance(sku, PromiseFanoutRequest):
        req = sku
    if req is not None:
        target_sku = req.sku
        dest = req.destination_pincode
        qty = req.requested_qty
        fit_conf = req.fit_confidence_score
    else:
        target_sku = sku or "SKU-4829-SILK-BLOUSE"
        dest = destination_pincode or "98101"
        qty = requested_qty
        fit_conf = fit_confidence_score

    agent_str = x_agent_id if isinstance(x_agent_id, str) else None
    if agent_str and "trust" in agent_str.lower():
        raise HTTPException(
            status_code=403,
            detail="Access Denied: Trust Analyst has no permission to invoke promise tools.",
        )

    product = vitrine_store.get_product(target_sku)
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU '{target_sku}' not found in live products_catalog.")

    cfg = vitrine_store.get_merchant_config()
    inv_rows = vitrine_store.list_inventory_nodes(target_sku)
    now = datetime.now(timezone.utc)
    deadline_dt = now + timedelta(hours=36.0)
    vertical_id = product.get("vertical_id", "apparel")
    unit_price = float(product.get("price", 0.0))

    candidates: List[Dict[str, Any]] = []
    for inv in inv_rows:
        node_id = inv["fulfilment_node_id"]
        sla = vitrine_store.get_carrier_sla(node_id, dest)
        cutoff_dt = now + timedelta(hours=float(sla.get("cutoff_offset_hours", 6.0)))

        atp = calculate_atp(inv["on_hand"], inv["reserved"], inv["safety_stock"], qty)
        transit = evaluate_transit_feasibility(now, cutoff_dt, float(sla["base_transit_hours"]), deadline_dt)
        margin = calculate_margin(
            unit_price=unit_price,
            landed_cost=float(inv["landed_cost"]),
            fulfilment_cost=float(inv["fulfilment_cost"]),
            shipping_cost=float(sla["shipping_cost"]),
            margin_floor_pct=float(cfg.get("margin_floor_pct", 18.0)),
            fit_confidence=fit_conf if vertical_id == "apparel" else None,
            return_handling_cost=float(cfg.get("return_handling_cost_usd", 14.0)),
            vertical_id=vertical_id,
        )

        candidates.append({
            "candidate_id": f"cand_{node_id.lower()}",
            "sku": target_sku,
            "product_title": product["title"],
            "vertical_id": vertical_id,
            "node_id": node_id,
            "origin_region": sla.get("origin_region", "US"),
            "on_hand": atp["on_hand"],
            "reserved": atp["reserved"],
            "safety_stock": atp["safety_stock"],
            "atp_units": atp["available_units"],
            "atp_satisfiable": atp["is_satisfiable"],
            "carrier_id": sla["carrier_id"],
            "service_level": sla.get("service_level", "Express"),
            "carrier_cutoff": cutoff_dt.isoformat(),
            "cutoff_delta_hours": transit["cutoff_delta_hours"],
            "cutoff_met": not transit["cutoff_missed"],
            "transit_hours": transit["transit_hours"],
            "isochrone_feasible": transit["is_feasible"],
            "unit_price": unit_price,
            "landed_cost": float(inv["landed_cost"]),
            "fulfilment_cost": float(inv["fulfilment_cost"]),
            "shipping_cost": float(sla["shipping_cost"]),
            "expected_return_risk_cost": margin["expected_return_risk_cost"],
            "margin_pct": margin["margin_pct"],
            "effective_margin_floor_pct": margin["margin_floor_pct"],
            "margin_floor_satisfied": not margin["violates_floor"],
            "freshness_days_remaining": inv.get("freshness_days_remaining"),
            "requires_cold_chain": bool(product.get("requires_cold_chain", False)),
            "cold_chain_capable": bool(sla.get("cold_chain_capable", False)),
            "warranty_months": int(product.get("warranty_months") or 0),
            "node_status": inv.get("node_status", "ACTIVE"),
            "supplier_risk_flag": bool(inv.get("supplier_risk_flag", False)),
            "computation_id": f"{atp['computation_id']}|{transit['computation_id']}|{margin['computation_id']}",
        })

    return {
        "status": "SUCCESS",
        "project": vitrine_store.project_id,
        "data_source": "firestore:inventory_nodes+carrier_sla_matrix+merchant_config",
        "evaluated_at": now.isoformat(),
        "sku": target_sku,
        "vertical_id": vertical_id,
        "destination": dest,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }


@mcp.tool()
def compute_atp(
    sku: Optional[str] = None,
    node_id: Optional[str] = None,
    on_hand: Optional[int] = None,
    reserved: Optional[int] = None,
    safety_stock: Optional[int] = None,
    requested_qty: int = 1,
    x_agent_id: Optional[str] = None,
    req: Optional[ComputeAtpRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Computes ATP using live Firestore `inventory_nodes` (or explicit overrides)."""
    if isinstance(sku, ComputeAtpRequest):
        req = sku
    target_sku = req.sku if req else (sku or "")
    target_node = req.node_id if req else (node_id or "DC-NORTH")
    req_q = req.requested_qty if req else requested_qty

    live_inv = vitrine_store.get_inventory_for_sku_node(target_sku, target_node) or {}
    oh = (req.on_hand if req and req.on_hand is not None else on_hand)
    res = (req.reserved if req and req.reserved is not None else reserved)
    safe = (req.safety_stock if req and req.safety_stock is not None else safety_stock)

    oh = int(oh if oh is not None else live_inv.get("on_hand", 0))
    res = int(res if res is not None else live_inv.get("reserved", 0))
    safe = int(safe if safe is not None else live_inv.get("safety_stock", 0))

    calc = calculate_atp(oh, res, safe, req_q)
    return {
        "status": "SUCCESS",
        "data_source": "firestore:inventory_nodes",
        "sku": target_sku,
        "node_id": target_node,
        "atp_units": calc["available_units"],
        "on_hand": calc["on_hand"],
        "reserved": calc["reserved"],
        "safety_stock_reserved": calc["safety_stock"],
        "requested_qty": calc["requested_quantity"],
        "condition_passed": calc["is_satisfiable"],
        "computation_id": calc["computation_id"],
    }


@mcp.tool()
def compute_transit(
    origin_node: Optional[str] = None,
    destination_pincode: Optional[str] = None,
    max_transit_hours: float = 24.0,
    x_agent_id: Optional[str] = None,
    req: Optional[ComputeTransitRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Queries live Firestore `carrier_sla_matrix` for route transit hours & cold-chain capability."""
    if isinstance(origin_node, ComputeTransitRequest):
        req = origin_node
    origin = req.origin_node if req else (origin_node or "DC-NORTH")
    dest = req.destination_pincode if req else (destination_pincode or "98101")
    max_t = req.max_transit_hours if req else max_transit_hours

    sla = vitrine_store.get_carrier_sla(origin, dest)
    transit = float(sla["base_transit_hours"])
    return {
        "status": "SUCCESS",
        "data_source": "firestore:carrier_sla_matrix",
        "corridor_id": sla["corridor_id"],
        "origin_node": origin,
        "destination_pincode": dest,
        "carrier_id": sla["carrier_id"],
        "transit_hours": transit,
        "shipping_cost": float(sla["shipping_cost"]),
        "cold_chain_capable": bool(sla.get("cold_chain_capable", False)),
        "max_transit_hours": max_t,
        "isochrone_feasible": transit <= max_t,
        "computation_id": f"calc-transit-{sla['corridor_id']}",
    }


@mcp.tool()
def get_carrier_cutoffs(
    carrier_id: Optional[str] = None,
    node_id: Optional[str] = None,
    destination_pincode: str = "98101",
    order_time_utc: Optional[str] = None,
    x_agent_id: Optional[str] = None,
    req: Optional[CarrierCutoffRequest] = None,
) -> Dict[str, Any]:
    """MCP Tool: Reads live dispatch cutoff schedule from Firestore `carrier_sla_matrix`."""
    if isinstance(carrier_id, CarrierCutoffRequest):
        req = carrier_id
    n_id = req.node_id if req else (node_id or "DC-NORTH")
    dest = req.destination_pincode if req else destination_pincode
    sla = vitrine_store.get_carrier_sla(n_id, dest)

    now = datetime.now(timezone.utc)
    cutoff_dt = now + timedelta(hours=float(sla.get("cutoff_offset_hours", 6.0)))
    deadline_dt = now + timedelta(hours=36.0)
    res = evaluate_transit_feasibility(now, cutoff_dt, float(sla["base_transit_hours"]), deadline_dt)

    return {
        "status": "SUCCESS",
        "data_source": "firestore:carrier_sla_matrix",
        "corridor_id": sla["corridor_id"],
        "carrier_id": sla["carrier_id"],
        "node_id": n_id,
        "carrier_cutoff_utc": cutoff_dt.isoformat(),
        "order_time_utc": order_time_utc or now.isoformat(),
        "cutoff_delta_hours": res["cutoff_delta_hours"],
        "cutoff_met": not res["cutoff_missed"],
        "reason": res["reason"],
        "computation_id": res["computation_id"],
    }


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8091))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
