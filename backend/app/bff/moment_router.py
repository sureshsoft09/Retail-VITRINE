"""VITRINE Moment Commerce, Real UCP/AP2 Checkout, Multi-Category Re-Index & Live Telemetry Router.

Mounted onto vitrine-bff to expose:
- Live Data-Driven Control Tower Metrics + 'What to Expect' Benchmarks + Merchant Voice Ops
- Real UCP 2026-08-25 + AP2 Cryptographic Checkout & Mock Wallet Signing (with attack test modes)
- Multimodal Moment Parser (Text, Voice Intent, Screenshot, Photo) + Shopper Wardrobe Memory
- Multi-Category Catalog + Live Reset / Gemini Vision Re-Index + Product Image Streaming
- Firestore/BigQuery Admin Tables (Carrier SLAs, Inventory Nodes, Vertical Gate Profiles)
- 3 Protocol-Native Business Models (VITRINE Verified Trust Mark, Insurable Promises, Assortment-Gap)
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from backend.app.bff.agent_client import run_live_multi_agent_with_gate
from backend.app.core.services.catalog_indexer import (
    _fetch_gcs_image_bytes,
    reindex_pending_products,
    render_product_svg,
)
from backend.app.core.services.moment_parser import parse_moment_constraints
from backend.app.core.services.transaction_engine import transaction_engine
from backend.app.gcp.bq import bq_client
from backend.app.gcp.store import vitrine_store
from backend.app.ucp.ap2_handler import AP2Handler
from backend.app.ucp.protocol import UCP_VERSION, vitrine_ucp_protocol

logger = logging.getLogger("vitrine-moment-router")
router = APIRouter(tags=["VITRINE Moment & UCP"])

# Mock shopper wallet for interactive Mobile Decision Sheet / Embedded UCP demo
_demo_wallet = AP2Handler(kid="vitrine-shopper-wallet-es256")


# ------------------------------------------------------------------
# Request Models
# ------------------------------------------------------------------
class UCPCreateCheckoutAPIRequest(BaseModel):
    sku: str
    quantity: int = 1
    pincode: str = "98101"
    requested_discount_pct: Optional[float] = None
    fit_confidence_score: Optional[float] = None
    persona: str = "honest_shopper"
    input_mode: str = "text"
    authorization_channel: str = "device_biometric"
    execution_mode: str = "live_multi_agent"  # live_multi_agent (default) | fast_deterministic


class UCPSignCompleteAPIRequest(BaseModel):
    authorization_channel: str = "device_biometric"  # device_biometric | passkey | voice (blocked!)
    attack_mode: str = "none"  # none | tamper | forged | replay
    buyer_profile: str = "https://vitrine-shopper-agent.example/.well-known/ucp"


class MomentExecuteRequest(BaseModel):
    prompt: str = ""
    input_mode: str = "text"  # text | voice | screenshot | photo
    preset_moment: Optional[str] = None
    apply_wardrobe: bool = True
    user_id: str = "demo-shopper"
    pincode: Optional[str] = None
    requested_discount_pct: Optional[float] = None
    fit_confidence_score: Optional[float] = None
    persona: str = "honest_shopper"
    execution_mode: str = "live_multi_agent"  # live_multi_agent (default) | fast_deterministic


class MerchantVoiceQueryRequest(BaseModel):
    question: str


class ReindexRequest(BaseModel):
    skus: Optional[List[str]] = None


# ------------------------------------------------------------------
# 1. Multi-Category Catalog, Images & Live Reset / Gemini Vision Re-Index
# ------------------------------------------------------------------
@router.get("/api/catalogue/products")
def list_catalog_products(
    vertical_id: Optional[str] = None,
    indexing_status: Optional[str] = None,
):
    """Returns multi-category catalog across Apparel, Electronics, and Quick-Commerce Grocery."""
    items = vitrine_store.list_products(vertical_id=vertical_id, indexing_status=indexing_status)
    return {
        "total": len(items),
        "coverage_summary": vitrine_store.get_catalog_coverage_summary(),
        "products": items,
    }


@router.get("/api/catalogue/products/{sku}/image")
def get_catalog_product_image(sku: str):
    """Streams real GCS JPEG when available, else returns crisp vertical-themed SVG card."""
    prod = vitrine_store.get_product(sku)
    if not prod:
        raise HTTPException(status_code=404, detail=f"SKU '{sku}' not found")
    gcs_bytes = _fetch_gcs_image_bytes(prod.get("image_gcs_uri", ""))
    if gcs_bytes:
        return Response(content=gcs_bytes, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=3600"})
    return Response(content=render_product_svg(prod), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=300"})


@router.post("/api/catalogue/reset-arrivals")
def reset_demo_arrivals():
    """Resets the 6 new-arrival SKUs back to RAW_PENDING for repeatable live re-indexing demos."""
    return vitrine_store.reset_demo_arrivals()


@router.post("/api/catalogue/reindex")
def reindex_catalog(req: Optional[ReindexRequest] = None):
    """Runs live Gemini 2.5 Flash Vision extraction on RAW_PENDING SKUs and updates Firestore + BigQuery."""
    return reindex_pending_products(target_skus=req.skus if req else None)


# ------------------------------------------------------------------
# 2. Real UCP 2026-08-25 + AP2 Cryptographic Checkout Endpoints
# ------------------------------------------------------------------
@router.get("/.well-known/ucp")
def bff_well_known_ucp(request: Request):
    """Official UCP 2026-08-25 BusinessSchema profile (4 transports: rest/mcp/a2a/embedded)."""
    return vitrine_ucp_protocol.build_discovery_profile(request_base_url=str(request.base_url).rstrip("/"))


@router.get("/.well-known/agent-card.json")
def bff_a2a_agent_card(request: Request):
    """Official A2A Agent Discovery Card."""
    return vitrine_ucp_protocol.build_a2a_agent_card(request_base_url=str(request.base_url).rstrip("/"))


@router.get("/schemas/{slug}.json")
def bff_extension_schema(slug: str):
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"VITRINE UCP Extension: {slug}",
        "ucp_version": UCP_VERSION,
        "authority": "com.cognizant.vitrine",
        "type": "object",
    }


@router.post("/mcp")
def bff_ucp_mcp(
    body: Dict[str, Any],
    request: Request,
    ucp_agent: Optional[str] = Header(default=None, alias="UCP-Agent"),
):
    """Official UCP MCP JSON-RPC 2.0 endpoint directly accessible on BFF."""
    return vitrine_ucp_protocol.handle_mcp_rpc(
        body=body,
        ucp_agent_header=ucp_agent,
        request_base_url=str(request.base_url).rstrip("/"),
    )


@router.post("/api/ucp/checkout/create")
async def api_create_ucp_checkout(req: UCPCreateCheckoutAPIRequest, request: Request):
    """Creates a real UCP Checkout via Live Multi-Agent (Vertex AI Agent Engine, default) or Fast Mode (~300ms)."""
    base_url = str(request.base_url).rstrip("/")
    profile_url = "https://vitrine-shopper-agent.example/.well-known/ucp"

    if req.execution_mode in ("live_multi_agent", "live_adk_agent"):
        cfg = vitrine_store.get_merchant_config()
        if cfg.get("kill_switch_active"):
            return {"ok": False, "error": {"code": -32000, "message": "merchant_kill_switch_active: autonomous checkouts paused by operator"}}

        txn_id = f"txn-ucp-ae-{uuid.uuid4().hex[:10]}"
        live_res = await run_live_multi_agent_with_gate(
            txn_id=txn_id,
            sku=req.sku,
            pincode=req.pincode,
            buyer_agent_id=profile_url,
            requested_discount_pct=req.requested_discount_pct,
            fit_confidence_score=req.fit_confidence_score,
            authorization_channel=req.authorization_channel,
        )
        wrapped = vitrine_ucp_protocol.create_checkout_from_verified_txn(
            txn_dict=live_res,
            ucp_agent_profile=profile_url,
            quantity=req.quantity,
            request_base_url=base_url,
        )
        if not wrapped.get("ok"):
            return {
                "ok": False,
                "execution_mode": "live_multi_agent",
                "orchestration_runtime": live_res.get("orchestration_runtime"),
                "vitrine_context": live_res,
                "error": wrapped.get("error"),
            }
        return {
            "ok": True,
            "execution_mode": "live_multi_agent",
            "orchestration_runtime": live_res.get("orchestration_runtime"),
            "checkout": wrapped["checkout"],
            "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
            "vitrine_context": live_res,
            "embed_url": f"/embed/checkout/{wrapped['checkout']['id']}",
        }

    rpc = vitrine_ucp_protocol.handle_mcp_rpc(
        body={
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex,
            "method": "tools/call",
            "params": {
                "name": "create_checkout",
                "arguments": {
                    "meta": {
                        "ucp-agent": {"profile": profile_url},
                        "idempotency-key": str(uuid.uuid4()),
                    },
                    "checkout": {
                        "line_items": [{"item": {"id": req.sku}, "quantity": req.quantity}],
                        "context": {
                            "address_country": "US",
                            "currency": "USD",
                            "postal_code": req.pincode,
                            "requested_discount_pct": req.requested_discount_pct,
                            "fit_confidence_score": req.fit_confidence_score,
                            "persona": req.persona,
                            "input_mode": req.input_mode,
                            "authorization_channel": req.authorization_channel,
                        },
                    },
                },
            },
        },
        request_base_url=base_url,
    )
    if "error" in rpc:
        return {"ok": False, "execution_mode": "fast_deterministic", "orchestration_runtime": "fast_deterministic_engine", "error": rpc["error"]}

    checkout = rpc["result"]["structuredContent"]
    ctx = vitrine_ucp_protocol.session_context.get(checkout["id"], {})
    return {
        "ok": True,
        "execution_mode": "fast_deterministic",
        "orchestration_runtime": "fast_deterministic_engine",
        "checkout": checkout,
        "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
        "vitrine_context": ctx.get("transaction_result", {}),
        "embed_url": f"/embed/checkout/{checkout['id']}",
    }


@router.get("/api/ucp/checkout/{checkout_id}")
def api_get_ucp_checkout(checkout_id: str):
    """Retrieves an active UCP checkout + VITRINE 12-Gate context (used by Embedded Widget & Mobile Decision Sheet)."""
    session = vitrine_ucp_protocol.sessions.get(checkout_id)
    if not session:
        raise HTTPException(status_code=404, detail=f"UCP Checkout '{checkout_id}' not found")
    ctx = vitrine_ucp_protocol.session_context.get(checkout_id, {})
    return {
        "checkout": session,
        "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
        "vitrine_context": ctx.get("transaction_result", {}),
        "ledger_record": ctx.get("ledger_record"),
        "checkout_hash": ctx.get("checkout_hash"),
    }


@router.post("/api/ucp/checkout/{checkout_id}/sign-and-complete")
def api_sign_and_complete_ucp_checkout(checkout_id: str, req: UCPSignCompleteAPIRequest, request: Request):
    """Verifies merchant ES256 JWS, mints buyer SD-JWT CheckoutMandate + PaymentMandate, and settles via MCP."""
    # Security Line (§5.2): Voice/audio channel can NEVER sign an AP2 mandate!
    if req.authorization_channel.lower() in ("voice", "audio", "speech"):
        raise HTTPException(
            status_code=403,
            detail="SECURITY POLICY (§5.2): Voice/audio channels can only state intent and may NEVER authorize an AP2 mandate. Use device biometric or passkey confirmation.",
        )

    session = vitrine_ucp_protocol.sessions.get(checkout_id)
    if not session:
        raise HTTPException(status_code=404, detail=f"UCP Checkout '{checkout_id}' not found")

    merchant_keys = [vitrine_ucp_protocol.signer.public_key]
    checkout_jwt = _demo_wallet.verify_merchant_authorization(session, merchant_keys)
    if not checkout_jwt:
        raise HTTPException(status_code=400, detail="Merchant detached ES256 JWS signature verification failed!")

    total_minor = next(t["amount"] for t in session["totals"] if t["type"] == "total")
    tamper_amt = max(1, total_minor - 100) if req.attack_mode == "tamper" else None
    forged = req.attack_mode == "forged"

    cm_token, pm_token, checkout_hash = _demo_wallet.create_mandates(
        checkout=session,
        checkout_jwt=checkout_jwt,
        merchant_name="VITRINE Autonomous Commerce",
        tamper_amount_minor=tamper_amt,
        use_forged_key=forged,
    )

    idem_key = f"replay-{checkout_id}" if req.attack_mode == "replay" else str(uuid.uuid4())
    rpc = vitrine_ucp_protocol.handle_mcp_rpc(
        body={
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex,
            "method": "tools/call",
            "params": {
                "name": "complete_checkout",
                "arguments": {
                    "meta": {
                        "ucp-agent": {"profile": req.buyer_profile, "keys": [_demo_wallet.public_key]},
                        "idempotency-key": idem_key,
                    },
                    "id": checkout_id,
                    "checkout": {
                        "payment": {
                            "instruments": [{
                                "id": "vitrine_wallet_card_1",
                                "handler_id": "vitrine_mock_wallet_card",
                                "type": "card",
                                "selected": True,
                                "credential": {"type": "ap2_payment_mandate", "token": pm_token},
                            }]
                        },
                        "ap2": {"checkout_mandate": cm_token},
                    },
                },
            },
        },
        request_base_url=str(request.base_url).rstrip("/"),
    )

    if "error" in rpc:
        return {
            "ok": False,
            "error": rpc["error"],
            "attack_mode": req.attack_mode,
            "checkout_hash": checkout_hash,
        }

    done = rpc["result"]["structuredContent"]
    ctx = vitrine_ucp_protocol.session_context.get(checkout_id, {})
    return {
        "ok": True,
        "checkout": done,
        "crypto_proof": {
            "merchant_jws": done["ap2"]["merchant_authorization"],
            "merchant_kid": vitrine_ucp_protocol.signer.public_key["kid"],
            "buyer_wallet_kid": _demo_wallet.public_key["kid"],
            "checkout_hash": checkout_hash,
            "checkout_mandate_sdjwt_preview": cm_token[:64] + "...",
            "payment_mandate_sdjwt_preview": pm_token[:64] + "...",
            "authorization_channel": req.authorization_channel,
        },
        "ledger_record": ctx.get("ledger_record"),
    }


# ------------------------------------------------------------------
# 3. Multimodal Moment Parser, Shopper Agent Flow & Wardrobe Memory
# ------------------------------------------------------------------
@router.post("/api/moment/parse-image")
async def parse_moment_with_image(
    prompt: str = Form(default=""),
    input_mode: str = Form(default="screenshot"),
    apply_wardrobe: bool = Form(default=True),
    user_id: str = Form(default="demo-shopper"),
    file: Optional[UploadFile] = File(default=None),
):
    """Parses an uploaded screenshot or product photo + optional voice/text note into structured constraints."""
    img_bytes = await file.read() if file else None
    parsed = parse_moment_constraints(
        prompt=prompt,
        input_mode=input_mode,
        image_bytes=img_bytes,
        mime_type=(file.content_type if file and file.content_type else "image/jpeg"),
        image_filename=(file.filename if file and file.filename else ""),
        apply_wardrobe=apply_wardrobe,
        user_id=user_id,
    )
    matches = bq_client.search_catalogue(
        query=parsed.search_query,
        mode="enriched",
        vertical_id=parsed.vertical_id,
        max_price=parsed.max_price_usd,
    )
    return {
        "parsed_constraints": parsed.model_dump(),
        "matches_count": len(matches),
        "candidates": matches[:5],
    }


@router.post("/api/moment/execute")
async def execute_moment_end_to_end(req: MomentExecuteRequest, request: Request):
    """End-to-End Moment Commerce Pipeline: Parse -> UCP Search -> Live Multi-Agent (default) or Fast Mode -> 12-Gate -> ES256 Checkout."""
    t0 = time.perf_counter()
    parsed = parse_moment_constraints(
        prompt=req.prompt,
        input_mode=req.input_mode,
        apply_wardrobe=req.apply_wardrobe,
        user_id=req.user_id,
        preset_moment=req.preset_moment,
    )
    pincode = req.pincode or parsed.destination_pincode
    base_url = str(request.base_url).rstrip("/")
    profile_url = f"https://vitrine-shopper.example/users/{req.user_id}"

    # 1. UCP Catalog Search over enriched multi-category catalog
    matches = bq_client.search_catalogue(
        query=parsed.search_query,
        mode="enriched",
        vertical_id=parsed.vertical_id,
        max_price=parsed.max_price_usd,
    )
    if not matches:
        matches = vitrine_store.list_products(vertical_id=parsed.vertical_id)

    chosen = matches[0]
    sku = chosen["sku"]

    commitments = bq_client.list_commitments(limit=50)
    chain_ok = bool(bq_client.verify_chain_integrity().get("verified", True))
    trust_mark = vitrine_store.compute_live_metrics(commitments, chain_verified=chain_ok)["trust_mark"]

    # 2A. Live Multi-Agent Path (DEFAULT): Vertex AI Agent Engine -> 4 ADK Sub-Agents -> 3 MCPs -> Authoritative Post-Agent 12-Gate -> ES256 Checkout
    if req.execution_mode in ("live_multi_agent", "live_adk_agent"):
        cfg = vitrine_store.get_merchant_config()
        if cfg.get("kill_switch_active"):
            return {
                "ok": False,
                "execution_mode": "live_multi_agent",
                "orchestration_runtime": "vertex_ai_agent_engine",
                "moment_latency_ms": max(15, int((time.perf_counter() - t0) * 1000)),
                "parsed_constraints": parsed.model_dump(),
                "chosen_sku": sku,
                "trust_mark": trust_mark,
                "error": {"code": -32000, "message": "merchant_kill_switch_active: autonomous checkouts paused by operator"},
            }

        txn_id = f"txn-moment-ae-{uuid.uuid4().hex[:10]}"
        live_res = await run_live_multi_agent_with_gate(
            txn_id=txn_id,
            sku=sku,
            pincode=pincode,
            buyer_agent_id=profile_url,
            natural_language_prompt=req.prompt or parsed.search_query,
            requested_discount_pct=req.requested_discount_pct,
            fit_confidence_score=req.fit_confidence_score,
            authorization_channel="device_biometric",
        )
        wrapped = vitrine_ucp_protocol.create_checkout_from_verified_txn(
            txn_dict=live_res,
            ucp_agent_profile=profile_url,
            quantity=1,
            request_base_url=base_url,
        )
        total_latency_ms = max(15, int((time.perf_counter() - t0) * 1000))
        if not wrapped.get("ok"):
            return {
                "ok": False,
                "execution_mode": "live_multi_agent",
                "orchestration_runtime": live_res.get("orchestration_runtime"),
                "moment_latency_ms": total_latency_ms,
                "parsed_constraints": parsed.model_dump(),
                "chosen_sku": sku,
                "vitrine_context": live_res,
                "trust_mark": trust_mark,
                "error": wrapped.get("error"),
            }
        checkout = wrapped["checkout"]
        return {
            "ok": True,
            "execution_mode": "live_multi_agent",
            "orchestration_runtime": live_res.get("orchestration_runtime"),
            "moment_latency_ms": total_latency_ms,
            "parsed_constraints": parsed.model_dump(),
            "checkout": checkout,
            "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
            "vitrine_context": live_res,
            "trust_mark": trust_mark,
            "embed_url": f"/embed/checkout/{checkout['id']}",
        }

    # 2B. Fast Mode (~300ms): In-process Deterministic Transaction Engine + 12-Gate + ES256 Checkout
    rpc = vitrine_ucp_protocol.handle_mcp_rpc(
        body={
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex,
            "method": "tools/call",
            "params": {
                "name": "create_checkout",
                "arguments": {
                    "meta": {
                        "ucp-agent": {"profile": profile_url},
                        "idempotency-key": str(uuid.uuid4()),
                    },
                    "checkout": {
                        "line_items": [{"item": {"id": sku}, "quantity": 1}],
                        "context": {
                            "address_country": "US",
                            "currency": "USD",
                            "postal_code": pincode,
                            "requested_discount_pct": req.requested_discount_pct,
                            "fit_confidence_score": req.fit_confidence_score,
                            "persona": req.persona,
                            "input_mode": parsed.input_mode,
                        },
                    },
                },
            },
        },
        request_base_url=base_url,
    )

    total_latency_ms = max(15, int((time.perf_counter() - t0) * 1000))
    if "error" in rpc:
        return {
            "ok": False,
            "execution_mode": "fast_deterministic",
            "orchestration_runtime": "fast_deterministic_engine",
            "moment_latency_ms": total_latency_ms,
            "parsed_constraints": parsed.model_dump(),
            "chosen_sku": sku,
            "trust_mark": trust_mark,
            "error": rpc["error"],
        }

    checkout = rpc["result"]["structuredContent"]
    ctx = vitrine_ucp_protocol.session_context.get(checkout["id"], {}).get("transaction_result", {})
    return {
        "ok": True,
        "execution_mode": "fast_deterministic",
        "orchestration_runtime": "fast_deterministic_engine",
        "moment_latency_ms": total_latency_ms,
        "parsed_constraints": parsed.model_dump(),
        "checkout": checkout,
        "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
        "vitrine_context": ctx,
        "trust_mark": trust_mark,
        "embed_url": f"/embed/checkout/{checkout['id']}",
    }


@router.get("/api/shopper/wardrobe/{user_id}")
def get_shopper_wardrobe(user_id: str = "demo-shopper"):
    return vitrine_store.get_wardrobe(user_id)


@router.put("/api/shopper/wardrobe/{user_id}")
def update_shopper_wardrobe(user_id: str, data: Dict[str, Any]):
    return vitrine_store.save_wardrobe(user_id, data)


@router.delete("/api/shopper/wardrobe/{user_id}")
def delete_shopper_wardrobe(user_id: str):
    return vitrine_store.clear_wardrobe(user_id)


# ------------------------------------------------------------------
# 4. Live Data-Driven Control Tower, Expected Impact Popup & 3 Business Models
# ------------------------------------------------------------------
@router.get("/api/control-tower/live-metrics")
def get_control_tower_live_metrics():
    """100% live telemetry computed directly from Firestore & BigQuery tables (zero hardcoded KPIs)."""
    commitments = bq_client.list_commitments(limit=100)
    chain_info = bq_client.verify_chain_integrity()
    chain_ok = bool(chain_info.get("verified", True))
    return vitrine_store.compute_live_metrics(commitments, chain_verified=chain_ok)


@router.get("/api/control-tower/expected-impact")
def get_expected_impact_popup():
    """Returns projected enterprise benchmarks & pricing model for the 'What to Expect from VITRINE' popup."""
    return {
        "title": "What to Expect from VITRINE at Enterprise Scale",
        "subtitle": "Projected commercial outcomes & protocol-native business model (separate from live telemetry on the Control Tower).",
        "headline_benchmarks": [
            {"label": "Agent Catalog Discoverability", "baseline": "~41% Raw", "expected": "90%–94%+ Enriched", "detail": "Gemini Vision + BigQuery AI.GENERATE turns dark inventory into agent-readable UCP attributes."},
            {"label": "Moment-to-Commitment Latency", "baseline": "Minutes (Multi-tab)", "expected": "< 8 Seconds End-to-End", "detail": "Inspiration (screenshot/photo/voice) to verified AP2 commitment in a single thumb-sized Decision Sheet."},
            {"label": "Fit-Driven Apparel Returns", "baseline": "25%–30% Industry Avg", "expected": "-20% to -35% Reduction", "detail": "Fit Assurance as Gate Condition #12 prices return risk into margin floors and blocks low-fit orders."},
            {"label": "Unkeepable / Hallucinated Promises", "baseline": "Unbounded LLM Risk", "expected": "0% Model-Authored Numbers", "detail": "11+ deterministic Cloud Run checks + fresh-context Adversarial Critic eliminate phantom promises."},
        ],
        "pricing_model": {
            "tagline": "You pay for promises that hold. If the gate blocks it, you pay nothing.",
            "tiers": [
                {"tier": "Protocol", "scope": "Conformant UCP 4-transport profile, Product Brain legibility, discovery", "model": "Subscription by SKU count"},
                {"tier": "Commitment", "scope": "Promise Engine, Adversarial Critic, 12-Gate, SHA-256 Audit Ledger", "model": "Per verified commitment"},
                {"tier": "Control", "scope": "Control Tower, Governance Guardrails, Buyer Trust Sentinel, Assortment-Gap", "model": "Subscription by seat / GMV band"},
                {"tier": "Sovereign", "scope": "Merchant-hosted private agents (Gemma / BYO Cloud), data residency", "model": "Enterprise license"},
            ],
        },
        "defensibility_moats": [
            "Configurable Vertical Gate Library (11 core invariants + pluggable Apparel, Electronics & Grocery packs)",
            "SHA-256 Cryptographic Ledger enabling Insurable Promises underwriting",
            "'VITRINE Verified' Protocol-Native Trust Mark published directly in /.well-known/ucp",
            "Assortment-Gap Unmet Demand Corpus capturing explicit agent constraint queries",
            "Multi-channel distribution: Google Cloud Marketplace, Merchant Center native_commerce & Shopify adapter",
        ],
    }


@router.post("/api/control-tower/voice-query")
def merchant_voice_ops_query(req: MerchantVoiceQueryRequest):
    """Merchant Voice Ops: answers operational questions live from Firestore & BigQuery telemetry."""
    q = (req.question or "").lower()
    commitments = bq_client.list_commitments(limit=100)
    chain_ok = bool(bq_client.verify_chain_integrity().get("verified", True))
    metrics = vitrine_store.compute_live_metrics(commitments, chain_verified=chain_ok)
    kpis = metrics["kpis"]
    cfg = metrics["merchant_config"]

    if any(k in q for k in ("lose", "lost", "block", "why", "fail", "gap", "unmet")):
        top_r = metrics["lost_reasons"][:3]
        summary_parts = [f"{r['reason']} ({r['count']} events, {r['pct']}%)" for r in top_r]
        gap_val = metrics["assortment_gap"]["estimated_unmet_demand_usd"]
        answer = (
            f"Top blocking drivers right now are: {', '.join(summary_parts) if summary_parts else 'none'}. "
            f"We recorded {metrics['assortment_gap']['total_signals']} unmet agent demand signals totaling ${gap_val:.2f} in recoverable demand, "
            f"and our Substitution Strategist autonomously recovered {kpis['substitution_recoveries_count']} of {kpis['critic_blocks_count']} blocked turns."
        )
    elif any(k in q for k in ("margin", "discount", "policy", "kill", "floor")):
        answer = (
            f"Average realized profit margin across live transactions is {kpis['average_realized_margin_pct']}% "
            f"(strictly governed above your {cfg['margin_floor_pct']}% margin floor). "
            f"Autonomous discount cap is {cfg['max_discount_pct']}%, max order is ${cfg['max_order_usd']}, "
            f"and the global Kill Switch is currently {'ACTIVE' if cfg['kill_switch_active'] else 'OFF'}."
        )
    elif any(k in q for k in ("catalog", "sku", "enrich", "index", "product")):
        answer = (
            f"Your multi-vertical catalog currently holds {kpis['total_skus']} SKUs across {kpis['active_vertical_packs']} verticals. "
            f"{kpis['enriched_skus']} SKUs are enriched ({kpis['catalog_coverage_pct']}% coverage) and "
            f"{kpis['raw_pending_skus']} new arrivals are pending Gemini Vision re-indexing."
        )
    elif any(k in q for k in ("latency", "speed", "moment", "fast")):
        answer = (
            f"Measured Moment-to-Commitment latency across {kpis['total_transaction_runs']} live runs is "
            f"p50 = {kpis['p50_moment_latency_ms']}ms and p95 = {kpis['p95_moment_latency_ms']}ms."
        )
    else:
        answer = (
            f"VITRINE live status: {kpis['win_rate_pct']}% negotiation win rate across {kpis['total_transaction_runs']} runs, "
            f"{kpis['promise_kept_pct']}% verified promise reliability ({metrics['insurable_promises']['underwriting_tier']}), "
            f"{kpis['catalog_coverage_pct']}% catalog coverage, and {kpis['quarantined_fraud_count']} quarantined hostile AP2 incidents."
        )

    return {
        "question": req.question,
        "answer": answer,
        "data_source": "LIVE_FIRESTORE_BIGQUERY",
        "snapshot_kpis": kpis,
    }


@router.get("/api/ledger/underwriting-pack")
def get_insurable_promises_underwriting_pack():
    """Exports an actuarial Underwriting Evidence Pack for the 'Insurable Promises' business model."""
    commitments = bq_client.list_commitments(limit=100)
    chain = bq_client.verify_chain_integrity()
    chain_ok = bool(chain.get("verified", True))
    metrics = vitrine_store.compute_live_metrics(commitments, chain_verified=chain_ok)
    return {
        "pack_id": f"uw-pack-{uuid.uuid4().hex[:8]}",
        "merchant_id": metrics["merchant_config"]["merchant_id"],
        "merchant_name": metrics["merchant_config"]["merchant_name"],
        "generated_at": metrics["computed_at"],
        "trust_mark": metrics["trust_mark"],
        "insurable_promises": metrics["insurable_promises"],
        "ledger_chain_verification": {
            "chain_status": chain.get("chain_status", "VALID"),
            "verified": chain_ok,
            "total_blocks": len(commitments),
            "latest_sha256_hash": chain.get("latest_hash", commitments[0]["current_hash"] if commitments else "0" * 64),
        },
        "active_guardrails": {
            "margin_floor_pct": metrics["merchant_config"]["margin_floor_pct"],
            "max_discount_pct": metrics["merchant_config"]["max_discount_pct"],
            "min_fit_confidence": metrics["merchant_config"]["min_fit_confidence"],
            "deterministic_gate_enforced": True,
        },
    }


# ------------------------------------------------------------------
# 5. Live Firestore + BigQuery Admin Tables (Carrier SLAs, Inventory, Gate Profiles)
# ------------------------------------------------------------------
@router.get("/api/admin/carrier-slas")
def admin_list_carrier_slas():
    slas = vitrine_store.list_carrier_slas()
    return {"total": len(slas), "corridors": slas}


@router.put("/api/admin/carrier-slas")
def admin_upsert_carrier_sla(sla: Dict[str, Any]):
    return vitrine_store.upsert_carrier_sla(sla)


@router.get("/api/admin/inventory")
def admin_list_inventory(sku: Optional[str] = None):
    rows = vitrine_store.list_inventory_nodes(sku=sku)
    return {"total": len(rows), "inventory": rows}


@router.put("/api/admin/inventory")
def admin_upsert_inventory(row: Dict[str, Any]):
    return vitrine_store.upsert_inventory_node(row)


@router.get("/api/admin/gate-profiles")
def admin_list_gate_profiles():
    profiles = vitrine_store.list_gate_profiles()
    return {"total": len(profiles), "profiles": profiles}


@router.put("/api/admin/gate-profiles/{vertical_id}")
def admin_update_gate_profile(vertical_id: str, profile: Dict[str, Any]):
    return vitrine_store.update_gate_profile(vertical_id, profile)
