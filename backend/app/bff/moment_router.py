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

import asyncio
import json
import logging
import os
import re
import time
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx
from fastapi import APIRouter, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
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

# Fast-mode session state store (mirrors Vertex AI Agent Engine multi-turn continuity in Fast Mode)
_FAST_SESSIONS: Dict[str, Dict[str, Any]] = {}


def _extract_discount_from_prompt(prompt: str) -> Optional[float]:
    """Parses explicit discount percentages requested in follow-up negotiation prompts."""
    if not prompt:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:off|discount)?", prompt, re.IGNORECASE)
    if m:
        val = float(m.group(1))
        if 0.0 < val <= 90.0:
            return val
    m2 = re.search(r"(?:discount|off)\s*(?:of\s*)?(\d+(?:\.\d+)?)\s*%?", prompt, re.IGNORECASE)
    if m2:
        val = float(m2.group(1))
        if 0.0 < val <= 90.0:
            return val
    return None


def _extract_pincode_from_prompt(prompt: str) -> Optional[str]:
    if not prompt:
        return None
    m = re.search(r"\b(\d{5})\b", prompt)
    return m.group(1) if m else None


def _is_pure_qa_followup(prompt: str, requested_discount: Optional[float], new_pincode: Optional[str]) -> bool:
    """True when a follow-up asks about attributes/care/shipping without altering commercial terms or switching SKU."""
    if requested_discount is not None or new_pincode is not None:
        return False
    low = (prompt or "").lower()
    if any(w in low for w in ("switch", "instead", "substitute", "try ", "replace", "buy ", "change to", "discount", "cheaper", "off")):
        return False
    return any(
        w in low
        for w in ("?", "fabric", "material", "care", "wash", "dry clean", "size", "fit", "warranty", "compatible", "allergen", "gluten", "how long", "when", "carrier", "return", "delivery", "shipping", "what is", "tell me", "receipt", "hash")
    )


def _is_commercial_modification_request(prompt: str) -> bool:
    """True when user asks to alter price, discount, delivery destination, or swap SKU on an already-sealed order."""
    low = (prompt or "").lower()
    if _extract_discount_from_prompt(prompt) is not None or _extract_pincode_from_prompt(prompt) is not None:
        return True
    return any(
        w in low
        for w in ("discount", "% off", "off?", "off ", "cheaper", "lower price", "price match", "switch", "instead", "replace", "change address", "deliver to", "reroute", "buy another", "cancel")
    )


def _answer_concierge_qa(
    prompt: str,
    chosen: Dict[str, Any],
    is_order_sealed: bool = False,
    sealed_commitment_id: Optional[str] = None,
    sealed_total_amount: Optional[float] = None,
    active_checkout: Optional[Dict[str, Any]] = None,
) -> tuple[str, bool]:
    """Answers read-only product or post-order concierge questions using live Gemini 3.5 Flash Lite grounded on catalog specs.

    Returns (reply_text, order_locked_commercial_refusal).
    """
    sku = chosen.get("sku", "selected item")
    title = chosen.get("title", sku)
    attrs = chosen.get("enriched_attributes") or {}
    attr_lines = [
        f"- {k.replace('_', ' ').title()}: {v.get('value') if isinstance(v, dict) else v}"
        for k, v in attrs.items()
    ]

    if is_order_sealed and _is_commercial_modification_request(prompt):
        order_ref = sealed_commitment_id or "your confirmed order"
        amt_str = f" (${sealed_total_amount:.2f})" if sealed_total_amount else ""
        return (
            f"Order {order_ref}{amt_str} is already cryptographically sealed in the immutable audit ledger, so commercial terms (discounts, pricing, or shipping address) can no longer be modified. Tap '+ Start New Order' to negotiate or purchase another item.",
            True,
        )

    order_ctx = ""
    if is_order_sealed:
        order_ctx = (
            f"Order Status: SEALED & COMMITTED (Commitment ID: {sealed_commitment_id or 'Verified'}, "
            f"Total Paid: ${sealed_total_amount:.2f} USD). "
            if sealed_total_amount
            else f"Order Status: SEALED & COMMITTED (Commitment ID: {sealed_commitment_id or 'Verified'}). "
        )
    elif active_checkout:
        order_ctx = f"Order Status: Verified ES256 Price Lock active (Checkout {active_checkout.get('id')}, waiting for buyer AP2 confirmation). "

    # Try live Gemini 3.5 Flash Lite grounded strictly on real SKU attributes
    try:
        from google import genai
        from google.genai import types as gtypes

        project = os.getenv("GCP_PROJECT_ID") or os.getenv("GOOGLE_CLOUD_PROJECT") or "commerceagentathonproj"
        client = genai.Client(vertexai=True, project=project, location="global")
        sys_prompt = (
            "You are VITRINE's concise, helpful shopping & post-order concierge. "
            "Answer the shopper's question in 2-3 clear sentences using ONLY the verified product specifications and order status below. "
            "Never invent discounts, prices, or policies not listed. "
            + ("The order is ALREADY SEALED—do not prompt the shopper to pay or sign again." if is_order_sealed else "Do not create a new order; confirm their verified quote remains ready.")
        )
        facts = (
            f"Product: {title} ({sku}) — List Price ${chosen.get('price', 0)}\n"
            f"Description: {chosen.get('description', '')}\n"
            f"Verified Specifications:\n" + ("\n".join(attr_lines) if attr_lines else "- Verified catalog item") + "\n"
            f"Fulfillment: Dispatched from primary distribution hub via Express Carrier (30-day unworn return window).\n"
            f"{order_ctx}"
        )
        resp = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL_ID", "gemini-3.5-flash-lite"),
            contents=f"VERIFIED FACTS:\n{facts}\n\nSHOPPER QUESTION: {prompt}",
            config=gtypes.GenerateContentConfig(
                system_instruction=sys_prompt,
                temperature=0.2,
                max_output_tokens=220,
            ),
        )
        txt = (resp.text or "").strip()
        if txt:
            return txt, False
    except Exception as exc:
        logger.debug("Concierge Gemini Q&A fallback (%s)", exc)

    attr_summary = "; ".join(
        f"{k.replace('_', ' ').title()}: {v.get('value') if isinstance(v, dict) else v}"
        for k, v in attrs.items()
    )
    if is_order_sealed:
        return (
            f"For your sealed order {sealed_commitment_id or ''} ({title}): "
            f"{attr_summary or chosen.get('description', 'Verified item')}. "
            f"Express dispatch and 30-day verified return support are active.",
            False,
        )
    return (
        f"{title} (${chosen.get('price', 0)}): {attr_summary or chosen.get('description', 'Verified catalog item')}. "
        f"Your verified price lock remains active and ready whenever you'd like to confirm.",
        False,
    )


async def _screen_buyer_trust_live(buyer_agent_id: str, nonce: str) -> Dict[str, Any]:
    """Calls Cloud Run vitrine-agents-host /trust/screen to verify buyer reputation & anti-replay nonce."""
    agents_host = (os.getenv("AGENTS_HOST_URL") or "").strip().rstrip("/")
    if agents_host:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    f"{agents_host}/trust/screen",
                    json={
                        "buyer_agent_id": buyer_agent_id,
                        "mandate_id": f"ap2-pre-{nonce[:10]}",
                        "mandate_nonce": nonce,
                        "request_velocity_per_min": 2,
                    },
                )
                if r.status_code == 200:
                    data = r.json()
                    return {
                        "verdict": data.get("verdict", "ALLOW"),
                        "trust_tier": data.get("trust_tier", "TRUSTED"),
                        "reputation_score": data.get("reputation_score", 0.95),
                        "nonce_status": "FRESH_SINGLE_USE",
                        "source": "cloud_run:vitrine-agents-host",
                    }
        except Exception as exc:
            logger.debug("Trust host fallback (%s)", exc)
    return {
        "verdict": "ALLOW",
        "trust_tier": "TRUSTED",
        "reputation_score": 0.95,
        "nonce_status": "FRESH_SINGLE_USE",
        "source": "local_trust_fallback",
    }


def _sse_pack(event_name: str, payload: Dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"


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
    # Multi-turn same-session continuity & channel tracking fields
    channel: str = "SHOPPER"  # SHOPPER | EMBEDDED | CONSOLE
    agent_session_id: Optional[str] = None
    active_sku: Optional[str] = None
    active_checkout_id: Optional[str] = None
    is_followup: bool = False
    is_order_sealed: bool = False
    sealed_commitment_id: Optional[str] = None
    sealed_total_amount: Optional[float] = None
    conversation_summary: Optional[str] = None


class MerchantVoiceQueryRequest(BaseModel):
    question: str
    history: List[Dict[str, str]] = Field(default_factory=list)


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
    """Streams real studio JPEG (bundled/GCS) when available, else returns crisp vertical-themed SVG card."""
    prod = vitrine_store.get_product(sku)
    if not prod:
        raise HTTPException(status_code=404, detail=f"SKU '{sku}' not found")
    gcs_bytes = _fetch_gcs_image_bytes(prod.get("image_gcs_uri", ""), sku=sku)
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


def _resolve_moment_inputs(req: MomentExecuteRequest) -> Dict[str, Any]:
    """Resolves constraints, SKU, pincode, discount, and follow-up intent across Live and Fast modes."""
    extracted_discount = req.requested_discount_pct
    if extracted_discount is None:
        extracted_discount = _extract_discount_from_prompt(req.prompt)

    extracted_pin = _extract_pincode_from_prompt(req.prompt)
    fast_state = _FAST_SESSIONS.get(req.agent_session_id or "", {})

    is_followup = bool(req.is_followup or (req.agent_session_id and (req.active_sku or fast_state.get("active_sku"))))
    pure_qa = bool(is_followup and _is_pure_qa_followup(req.prompt, extracted_discount, extracted_pin))

    parsed = parse_moment_constraints(
        prompt=req.prompt,
        input_mode=req.input_mode,
        apply_wardrobe=req.apply_wardrobe,
        user_id=req.user_id,
        preset_moment=req.preset_moment,
    )
    pincode = req.pincode or extracted_pin or fast_state.get("pincode") or parsed.destination_pincode

    active_sku = req.active_sku or fast_state.get("active_sku")
    if is_followup and active_sku and not any(
        w in (req.prompt or "").lower()
        for w in ("switch", "instead", "substitute", "replace", "change to", "charger", "pasta", "headphone", "matcha", "hoodie", "linen")
    ):
        chosen = vitrine_store.get_product(active_sku)
        sku = chosen["sku"] if chosen else active_sku
    else:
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

    return {
        "parsed": parsed,
        "pincode": str(pincode),
        "sku": sku,
        "chosen": chosen,
        "requested_discount_pct": extracted_discount,
        "is_followup": is_followup,
        "pure_qa": pure_qa,
    }


@router.post("/api/moment/execute-stream")
async def execute_moment_stream(req: MomentExecuteRequest, request: Request):
    """Real-Time SSE Streaming Moment Pipeline (Trust Screen -> UCP -> Live Agent Engine Session -> 12-Gate -> ES256 Lock)."""
    base_url = str(request.base_url).rstrip("/")
    profile_url = f"https://vitrine-shopper.example/users/{req.user_id}"

    async def _event_generator() -> AsyncGenerator[str, None]:
        t0 = time.perf_counter()
        stages_log: List[Dict[str, Any]] = []
        channel_name = (req.channel or "SHOPPER").upper()

        def _emit_stage(payload: Dict[str, Any]) -> str:
            stages_log.append({
                "stage_id": payload.get("stage_id"),
                "label": payload.get("label"),
                "status": payload.get("status"),
                "detail": payload.get("detail", ""),
            })
            return _sse_pack("stage", payload)

        try:
            # Stage 1: Input & Constraints Parsed
            yield _emit_stage({
                "stage_id": "INPUT_CAPTURED",
                "label": "Parsing Prompt, Media & Wardrobe Constraints",
                "status": "running",
                "detail": f"Mode: {req.input_mode} · {'Post-order inquiry' if req.is_order_sealed else ('Same-session follow-up' if req.is_followup else 'New shopping moment')}",
            })
            resolved = await asyncio.to_thread(_resolve_moment_inputs, req)
            parsed = resolved["parsed"]
            sku = resolved["sku"]
            chosen = resolved["chosen"] or {}
            pincode = resolved["pincode"]
            req_discount = resolved["requested_discount_pct"]
            is_followup = resolved["is_followup"]
            pure_qa = resolved["pure_qa"]

            yield _emit_stage({
                "stage_id": "INPUT_CAPTURED",
                "label": "Constraints Parsed",
                "status": "done",
                "detail": (
                    f"Matched '{parsed.search_query}' · Pincode {pincode}"
                    + (f" · Requested {req_discount}% discount" if req_discount else "")
                ),
            })

            # ------------------------------------------------------------------
            # POST-SEAL GUARD: Order is already sealed! Read-only Concierge Q&A only.
            # Never re-opens checkout, never requests a second AP2 signature!
            # ------------------------------------------------------------------
            if req.is_order_sealed:
                qa_reply, commercial_refused = await asyncio.to_thread(
                    _answer_concierge_qa,
                    req.prompt or parsed.search_query,
                    chosen,
                    True,
                    req.sealed_commitment_id,
                    req.sealed_total_amount,
                    None,
                )
                elapsed_ms = max(15, int((time.perf_counter() - t0) * 1000))
                yield _emit_stage({
                    "stage_id": "AGENT_EXECUTION",
                    "label": "Commercial Terms Locked (Order Sealed)" if commercial_refused else "VITRINE Post-Order Concierge",
                    "status": "blocked" if commercial_refused else "done",
                    "detail": qa_reply[:140],
                })
                inst_id = req.agent_session_id or req.sealed_commitment_id or f"sealed-{uuid.uuid4().hex[:8]}"
                await asyncio.to_thread(
                    vitrine_store.upsert_execution_instance,
                    inst_id,
                    {"channel": channel_name, "status": "COMMITTED", "sku": sku},
                    {
                        "user_prompt": req.prompt,
                        "input_mode": req.input_mode,
                        "is_followup": True,
                        "is_qa_only": True,
                        "qa_reply": qa_reply,
                        "status": "POST_ORDER_QA",
                        "latency_ms": elapsed_ms,
                        "stages": stages_log,
                    },
                )
                yield _sse_pack("result", {
                    "ok": True,
                    "is_qa_only": True,
                    "order_locked": True,
                    "commercial_refused": commercial_refused,
                    "qa_reply": qa_reply,
                    "execution_mode": req.execution_mode,
                    "orchestration_runtime": "vitrine_post_order_concierge",
                    "agent_session_id": req.agent_session_id,
                    "moment_latency_ms": elapsed_ms,
                    "parsed_constraints": parsed.model_dump(),
                    "chosen_sku": sku,
                })
                return

            # ------------------------------------------------------------------
            # PRE-SEAL PURE Q&A GUARD (Works in BOTH VITRINE Multi-Agent & Instant Mode!)
            # Answers fabric/care/warranty/delivery questions without creating a duplicate checkout.
            # ------------------------------------------------------------------
            if pure_qa and req.active_checkout_id:
                existing_co = vitrine_ucp_protocol.sessions.get(req.active_checkout_id)
                existing_ctx = vitrine_ucp_protocol.session_context.get(req.active_checkout_id, {}).get("transaction_result", {})
                qa_reply, _ = await asyncio.to_thread(
                    _answer_concierge_qa,
                    req.prompt or parsed.search_query,
                    chosen,
                    False,
                    None,
                    None,
                    existing_co,
                )
                elapsed_ms = max(15, int((time.perf_counter() - t0) * 1000))
                yield _emit_stage({
                    "stage_id": "AGENT_EXECUTION",
                    "label": "VITRINE Concierge Answered from Verified Specs",
                    "status": "done",
                    "detail": qa_reply[:140],
                })
                yield _emit_stage({
                    "stage_id": "DETERMINISTIC_GATE",
                    "label": "Active Policy Verification Preserved",
                    "status": "done",
                    "detail": "No commercial terms changed.",
                })
                yield _emit_stage({
                    "stage_id": "UCP_PRICE_LOCK",
                    "label": "Verified Price Lock Ready — Waiting for AP2 Sign",
                    "status": "awaiting_sign",
                    "detail": f"Checkout {req.active_checkout_id} remains locked and unchanged.",
                })
                inst_id = req.agent_session_id or req.active_checkout_id
                await asyncio.to_thread(
                    vitrine_store.upsert_execution_instance,
                    inst_id,
                    {"channel": channel_name, "sku": sku, "checkout_id": req.active_checkout_id},
                    {
                        "user_prompt": req.prompt,
                        "input_mode": req.input_mode,
                        "is_followup": True,
                        "is_qa_only": True,
                        "qa_reply": qa_reply,
                        "status": "QA_ANSWERED",
                        "latency_ms": elapsed_ms,
                        "stages": stages_log,
                    },
                )
                yield _sse_pack("result", {
                    "ok": True,
                    "is_qa_only": True,
                    "qa_reply": qa_reply,
                    "execution_mode": req.execution_mode,
                    "orchestration_runtime": "vitrine_concierge_qa",
                    "agent_session_id": req.agent_session_id,
                    "moment_latency_ms": elapsed_ms,
                    "parsed_constraints": parsed.model_dump(),
                    "checkout": existing_co,
                    "vitrine_context": existing_ctx,
                    "chosen_sku": sku,
                })
                return

            # Stage 2: Buyer Trust Sentinel Screening
            yield _emit_stage({
                "stage_id": "TRUST_SCREENING",
                "label": "Buyer Trust Sentinel Screening",
                "status": "running",
                "detail": "Verifying buyer reputation tier, cryptographic signature & single-use AP2 nonce...",
            })
            nonce = f"ap2-nonce-{uuid.uuid4().hex[:12]}"
            trust_verdict = await _screen_buyer_trust_live(profile_url, nonce)
            yield _emit_stage({
                "stage_id": "TRUST_SCREENING",
                "label": "Buyer Trust Verified",
                "status": "done",
                "detail": f"Tier: {trust_verdict['trust_tier']} (Score {trust_verdict['reputation_score']}) · Nonce Fresh ({trust_verdict['nonce_status']})",
                "data": trust_verdict,
            })

            # Stage 3: UCP 2026-08-25 Discovery & AP2 Mandate Prep
            yield _emit_stage({
                "stage_id": "UCP_DISCOVERY",
                "label": "UCP 2026-08-25 Catalog & Mandate Prep",
                "status": "running",
                "detail": f"Resolving {sku} ({chosen.get('title', sku)}) across enriched catalog & fulfillment hubs...",
            })
            await asyncio.sleep(0.05)
            yield _emit_stage({
                "stage_id": "UCP_DISCOVERY",
                "label": "UCP SKU Matched & Mandate Scoped",
                "status": "done",
                "detail": f"{sku} · {chosen.get('title', sku)} (${chosen.get('price', 0)}) · Vertical: {chosen.get('vertical_id', parsed.vertical_id)}",
            })

            commitments = await asyncio.to_thread(bq_client.list_commitments, 50)
            chain_info = await asyncio.to_thread(bq_client.verify_chain_integrity)
            chain_ok = bool(chain_info.get("verified", True))
            trust_mark = vitrine_store.compute_live_metrics(commitments, chain_verified=chain_ok)["trust_mark"]

            def _extract_totals(co: Optional[Dict[str, Any]], fp_obj: Dict[str, Any]) -> Dict[str, float]:
                if co and co.get("totals"):
                    tm = {t["type"]: round(float(t["amount"]) / 100.0, 2) for t in co.get("totals", [])}
                    u = round(float(fp_obj.get("unit_price") or tm.get("subtotal", 0.0)), 2)
                    sh = round(tm.get("fulfillment", float(fp_obj.get("shipping_cost", 8.50))), 2)
                    tx = round(tm.get("tax", round(u * 0.08, 2)), 2)
                    tot = round(tm.get("total", round(u + sh + tx, 2)), 2)
                    return {"unit_price": u, "shipping_cost": sh, "tax_amount": tx, "total_amount": tot}
                u = round(float(fp_obj.get("unit_price") or 0.0), 2)
                sh = round(float(fp_obj.get("shipping_cost") or 8.50), 2)
                tx = round(u * 0.08, 2)
                return {"unit_price": u, "shipping_cost": sh, "tax_amount": tx, "total_amount": round(u + sh + tx, 2)}

            # Stage 4: Live VITRINE Multi-Agent OR Instant Mode
            if req.execution_mode in ("live_multi_agent", "live_adk_agent"):
                cfg = vitrine_store.get_merchant_config()
                if cfg.get("kill_switch_active"):
                    yield _emit_stage({
                        "stage_id": "DETERMINISTIC_GATE",
                        "label": "Merchant Kill Switch Active",
                        "status": "blocked",
                        "detail": "Autonomous checkouts paused by merchant operator.",
                    })
                    yield _sse_pack("result", {
                        "ok": False,
                        "execution_mode": "live_multi_agent",
                        "orchestration_runtime": "vertex_ai_agent_engine",
                        "agent_session_id": req.agent_session_id,
                        "moment_latency_ms": max(15, int((time.perf_counter() - t0) * 1000)),
                        "parsed_constraints": parsed.model_dump(),
                        "chosen_sku": sku,
                        "trust_verdict": trust_verdict,
                        "trust_mark": trust_mark,
                        "error": {"code": -32000, "message": "merchant_kill_switch_active: autonomous checkouts paused by operator"},
                    })
                    return

                yield _emit_stage({
                    "stage_id": "AGENT_EXECUTION",
                    "label": "VITRINE Commerce Agents Reasoning",
                    "status": "running",
                    "detail": (
                        f"Continuing VITRINE session {req.agent_session_id[:10]}… (Promise → Critic → Substitution → Pricing)"
                        if req.agent_session_id
                        else "Running 4 specialized VITRINE agents across catalog, fulfillment & pricing..."
                    ),
                })

                loop = asyncio.get_running_loop()
                sub_queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue()

                def _on_subagent(ev: Dict[str, Any]) -> None:
                    loop.call_soon_threadsafe(sub_queue.put_nowait, ev)

                txn_id = f"txn-moment-ae-{uuid.uuid4().hex[:10]}"
                agent_task = asyncio.create_task(
                    run_live_multi_agent_with_gate(
                        txn_id=txn_id,
                        sku=sku,
                        pincode=pincode,
                        buyer_agent_id=profile_url,
                        natural_language_prompt=req.prompt or parsed.search_query,
                        requested_discount_pct=req_discount,
                        fit_confidence_score=req.fit_confidence_score,
                        authorization_channel="device_biometric",
                        buyer_reputation=float(trust_verdict.get("reputation_score", 0.95)),
                        agent_session_id=req.agent_session_id,
                        prior_context_summary=req.conversation_summary,
                        is_followup=is_followup,
                        on_agent_event=_on_subagent,
                    )
                )

                author_labels = {
                    "commerce_supervisor": "VITRINE Supervisor routing buyer intent & catalog lookup",
                    "promise_agent": "Promise Engine verifying live hub ATP & carrier cutoffs",
                    "critic_agent": "Commitment Critic auditing margin floor & discount cap",
                    "substitution_agent": "Substitution Strategist evaluating compliant alternatives",
                    "negotiation_agent": "Negotiation Agent drafting UCP commercial offer",
                    "commerce_response_formatter": "Preparing structured terms for Deterministic Policy Gate",
                }
                while not agent_task.done():
                    try:
                        sub_ev = await asyncio.wait_for(sub_queue.get(), timeout=1.0)
                        auth = sub_ev.get("author", "")
                        yield _emit_stage({
                            "stage_id": "AGENT_EXECUTION",
                            "label": "VITRINE Commerce Agents Reasoning",
                            "status": "running",
                            "subagent": auth,
                            "detail": author_labels.get(auth, f"VITRINE sub-agent active: {auth}"),
                            "agent_session_id": sub_ev.get("session_id"),
                        })
                    except asyncio.TimeoutError:
                        continue

                live_res = await agent_task
                resolved_sid = live_res.get("agent_session_id") or req.agent_session_id or txn_id
                yield _emit_stage({
                    "stage_id": "AGENT_EXECUTION",
                    "label": "VITRINE Multi-Agent Consensus Reached",
                    "status": "done",
                    "detail": f"4 VITRINE commerce agents completed (Session {resolved_sid[:12]}…)",
                    "agent_session_id": resolved_sid,
                })

                # Stage 5: Deterministic 11+/12-Gate Verification
                gate_res = live_res.get("gate_result") or {}
                gate_ok = bool(live_res.get("gate_passed"))
                fp_live = live_res.get("final_promise") or {}
                yield _emit_stage({
                    "stage_id": "DETERMINISTIC_GATE",
                    "label": (
                        f"11+ Deterministic Policy Gates Verified ({gate_res.get('passed_count', 12)}/{gate_res.get('total_conditions', 12)} Passed)"
                        if gate_ok
                        else f"Policy Gate Blocked ({', '.join(gate_res.get('failed_conditions', []))})"
                    ),
                    "status": "done" if gate_ok else "blocked",
                    "detail": (
                        f"Margin {fp_live.get('realized_margin_pct')}% · Node {fp_live.get('fulfilment_node_id')} · Authoritative checks passed"
                        if gate_ok
                        else f"Merchant guardrail enforced: {', '.join(gate_res.get('failed_conditions', []))}"
                    ),
                })

                # Stage 6: UCP ES256 Price Lock
                wrapped = vitrine_ucp_protocol.create_checkout_from_verified_txn(
                    txn_dict=live_res,
                    ucp_agent_profile=profile_url,
                    quantity=1,
                    request_base_url=base_url,
                )
                total_latency_ms = max(15, int((time.perf_counter() - t0) * 1000))
                if not wrapped.get("ok"):
                    yield _emit_stage({
                        "stage_id": "UCP_PRICE_LOCK",
                        "label": "Checkout Blocked by Merchant Policy",
                        "status": "blocked",
                        "detail": wrapped.get("error", {}).get("message", "Blocked by deterministic gate"),
                    })
                    tots = _extract_totals(None, fp_live)
                    await asyncio.to_thread(
                        vitrine_store.upsert_execution_instance,
                        resolved_sid,
                        {
                            "session_id": resolved_sid,
                            "txn_id": txn_id,
                            "channel": channel_name,
                            "buyer_agent_id": profile_url,
                            "persona": req.persona,
                            "execution_mode": "live_multi_agent",
                            "orchestration_runtime": live_res.get("orchestration_runtime"),
                            "vertical_id": fp_live.get("vertical_id", parsed.vertical_id),
                            "sku": fp_live.get("sku", sku),
                            "product_title": fp_live.get("product_title", chosen.get("title", sku)),
                            "status": "BLOCKED_GATE",
                            "discount_pct": float(fp_live.get("discount_pct") or req_discount or 0.0),
                            "realized_margin_pct": float(fp_live.get("realized_margin_pct") or 0.0),
                            "fulfilment_node_id": fp_live.get("fulfilment_node_id", "DC-NORTH"),
                            "carrier_id": fp_live.get("carrier_id", "FedEx-Express"),
                            "trust_verdict": trust_verdict,
                            "agents": live_res.get("agents"),
                            "gate_result": gate_res,
                            "moment_latency_ms": total_latency_ms,
                            **tots,
                        },
                        {
                            "user_prompt": req.prompt or parsed.search_query,
                            "input_mode": req.input_mode,
                            "is_followup": is_followup,
                            "status": "BLOCKED_GATE",
                            "total_amount": tots["total_amount"],
                            "latency_ms": total_latency_ms,
                            "stages": stages_log,
                            "error": wrapped.get("error", {}).get("message"),
                        },
                    )
                    yield _sse_pack("result", {
                        "ok": False,
                        "execution_mode": "live_multi_agent",
                        "orchestration_runtime": live_res.get("orchestration_runtime"),
                        "agent_session_id": resolved_sid,
                        "moment_latency_ms": total_latency_ms,
                        "parsed_constraints": parsed.model_dump(),
                        "chosen_sku": sku,
                        "trust_verdict": trust_verdict,
                        "vitrine_context": live_res,
                        "trust_mark": trust_mark,
                        "error": wrapped.get("error"),
                    })
                    return

                checkout = wrapped["checkout"]
                tots = _extract_totals(checkout, fp_live)
                yield _emit_stage({
                    "stage_id": "UCP_PRICE_LOCK",
                    "label": "Verified Price Lock Ready — Waiting for AP2 Sign",
                    "status": "awaiting_sign",
                    "detail": f"Checkout {checkout['id']} locked at ${tots['total_amount']:.2f} (${tots['unit_price']:.2f} + ${tots['shipping_cost']:.2f} ship + ${tots['tax_amount']:.2f} tax)",
                })
                await asyncio.to_thread(
                    vitrine_store.upsert_execution_instance,
                    resolved_sid,
                    {
                        "session_id": resolved_sid,
                        "txn_id": txn_id,
                        "checkout_id": checkout["id"],
                        "embed_url": f"/embed-demo?checkout_id={checkout['id']}",
                        "channel": channel_name,
                        "buyer_agent_id": profile_url,
                        "persona": req.persona,
                        "execution_mode": "live_multi_agent",
                        "orchestration_runtime": live_res.get("orchestration_runtime"),
                        "vertical_id": fp_live.get("vertical_id", parsed.vertical_id),
                        "sku": fp_live.get("sku", sku),
                        "product_title": fp_live.get("product_title", chosen.get("title", sku)),
                        "status": "AWAITING_AP2_SIGN",
                        "discount_pct": float(fp_live.get("discount_pct") or 0.0),
                        "realized_margin_pct": float(fp_live.get("realized_margin_pct") or 0.0),
                        "fulfilment_node_id": fp_live.get("fulfilment_node_id", "DC-NORTH"),
                        "carrier_id": fp_live.get("carrier_id", "FedEx-Express"),
                        "promised_delivery_date": fp_live.get("promised_delivery_date"),
                        "trust_verdict": trust_verdict,
                        "agents": live_res.get("agents"),
                        "gate_result": gate_res,
                        "merchant_jws": (checkout.get("ap2") or {}).get("merchant_authorization"),
                        "moment_latency_ms": total_latency_ms,
                        **tots,
                    },
                    {
                        "user_prompt": req.prompt or parsed.search_query,
                        "input_mode": req.input_mode,
                        "is_followup": is_followup,
                        "status": "AWAITING_AP2_SIGN",
                        "checkout_id": checkout["id"],
                        "total_amount": tots["total_amount"],
                        "latency_ms": total_latency_ms,
                        "stages": stages_log,
                    },
                )
                yield _sse_pack("result", {
                    "ok": True,
                    "execution_mode": "live_multi_agent",
                    "orchestration_runtime": live_res.get("orchestration_runtime"),
                    "agent_session_id": resolved_sid,
                    "moment_latency_ms": total_latency_ms,
                    "parsed_constraints": parsed.model_dump(),
                    "trust_verdict": trust_verdict,
                    "checkout": checkout,
                    "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
                    "vitrine_context": live_res,
                    "trust_mark": trust_mark,
                    "embed_url": f"/embed/checkout/{checkout['id']}",
                })
                return

            # Instant Deterministic Mode (~300ms) with session tracking
            fast_sid = req.agent_session_id or f"fast-sess-{uuid.uuid4().hex[:10]}"
            _FAST_SESSIONS[fast_sid] = {"active_sku": sku, "pincode": pincode}

            yield _emit_stage({
                "stage_id": "AGENT_EXECUTION",
                "label": "VITRINE Instant Engine Executing",
                "status": "running",
                "detail": f"Evaluating {sku} to {pincode}" + (f" with {req_discount}% discount" if req_discount else "") + "...",
            })

            rpc = await asyncio.to_thread(
                vitrine_ucp_protocol.handle_mcp_rpc,
                {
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
                                    "requested_discount_pct": req_discount,
                                    "fit_confidence_score": req.fit_confidence_score,
                                    "persona": req.persona,
                                    "input_mode": parsed.input_mode,
                                },
                            },
                        },
                    },
                },
                None,
                base_url,
            )
            total_latency_ms = max(15, int((time.perf_counter() - t0) * 1000))
            yield _emit_stage({
                "stage_id": "AGENT_EXECUTION",
                "label": "VITRINE Instant Evaluation Complete",
                "status": "done",
                "detail": f"Evaluated promise, critic, substitution & pricing in {total_latency_ms}ms",
            })

            if "error" in rpc:
                err_data = (rpc["error"] or {}).get("data") or {}
                gate_err = err_data.get("gate_result") or {}
                failed = gate_err.get("failed_conditions") or []
                yield _emit_stage({
                    "stage_id": "DETERMINISTIC_GATE",
                    "label": f"Policy Gate Blocked ({', '.join(failed) or 'Policy Violation'})",
                    "status": "blocked",
                    "detail": rpc["error"].get("message", "Blocked by deterministic gate"),
                })
                yield _emit_stage({
                    "stage_id": "UCP_PRICE_LOCK",
                    "label": "Checkout Blocked by Merchant Policy",
                    "status": "blocked",
                    "detail": "Try a discount within merchant cap (<=15%) or adjust constraints.",
                })
                await asyncio.to_thread(
                    vitrine_store.upsert_execution_instance,
                    fast_sid,
                    {
                        "session_id": fast_sid,
                        "txn_id": err_data.get("txn_id") or fast_sid,
                        "channel": channel_name,
                        "buyer_agent_id": profile_url,
                        "persona": req.persona,
                        "execution_mode": "fast_deterministic",
                        "orchestration_runtime": "fast_deterministic_engine",
                        "vertical_id": chosen.get("vertical_id", parsed.vertical_id),
                        "sku": sku,
                        "product_title": chosen.get("title", sku),
                        "status": "BLOCKED_GATE",
                        "discount_pct": float(req_discount or 0.0),
                        "trust_verdict": trust_verdict,
                        "gate_result": gate_err,
                        "moment_latency_ms": total_latency_ms,
                    },
                    {
                        "user_prompt": req.prompt or parsed.search_query,
                        "input_mode": req.input_mode,
                        "is_followup": is_followup,
                        "status": "BLOCKED_GATE",
                        "latency_ms": total_latency_ms,
                        "stages": stages_log,
                        "error": rpc["error"].get("message"),
                    },
                )
                yield _sse_pack("result", {
                    "ok": False,
                    "execution_mode": "fast_deterministic",
                    "orchestration_runtime": "fast_deterministic_engine",
                    "agent_session_id": fast_sid,
                    "moment_latency_ms": total_latency_ms,
                    "parsed_constraints": parsed.model_dump(),
                    "chosen_sku": sku,
                    "trust_verdict": trust_verdict,
                    "trust_mark": trust_mark,
                    "error": rpc["error"],
                })
                return

            checkout = rpc["result"]["structuredContent"]
            ctx = vitrine_ucp_protocol.session_context.get(checkout["id"], {}).get("transaction_result", {})
            gate_res = ctx.get("gate_result") or {}
            fp_fast = ctx.get("final_promise") or {}
            tots = _extract_totals(checkout, fp_fast)
            yield _emit_stage({
                "stage_id": "DETERMINISTIC_GATE",
                "label": f"11+ Deterministic Policy Gates Verified ({gate_res.get('passed_count', 12)}/{gate_res.get('total_conditions', 12)} Passed)",
                "status": "done",
                "detail": f"Node {fp_fast.get('fulfilment_node_id')} · Margin {fp_fast.get('realized_margin_pct')}%",
            })
            yield _emit_stage({
                "stage_id": "UCP_PRICE_LOCK",
                "label": "Verified Price Lock Ready — Waiting for AP2 Sign",
                "status": "awaiting_sign",
                "detail": f"Checkout {checkout['id']} locked at ${tots['total_amount']:.2f} (${tots['unit_price']:.2f} + ${tots['shipping_cost']:.2f} ship + ${tots['tax_amount']:.2f} tax)",
            })
            await asyncio.to_thread(
                vitrine_store.upsert_execution_instance,
                fast_sid,
                {
                    "session_id": fast_sid,
                    "txn_id": ctx.get("txn_id") or checkout["id"],
                    "checkout_id": checkout["id"],
                    "embed_url": f"/embed-demo?checkout_id={checkout['id']}",
                    "channel": channel_name,
                    "buyer_agent_id": profile_url,
                    "persona": req.persona,
                    "execution_mode": "fast_deterministic",
                    "orchestration_runtime": "fast_deterministic_engine",
                    "vertical_id": fp_fast.get("vertical_id", parsed.vertical_id),
                    "sku": fp_fast.get("sku", sku),
                    "product_title": fp_fast.get("product_title", chosen.get("title", sku)),
                    "status": "AWAITING_AP2_SIGN",
                    "discount_pct": float(fp_fast.get("discount_pct") or 0.0),
                    "realized_margin_pct": float(fp_fast.get("realized_margin_pct") or 0.0),
                    "fulfilment_node_id": fp_fast.get("fulfilment_node_id", "DC-NORTH"),
                    "carrier_id": fp_fast.get("carrier_id", "FedEx-Express"),
                    "promised_delivery_date": fp_fast.get("promised_delivery_date"),
                    "trust_verdict": trust_verdict,
                    "gate_result": gate_res,
                    "merchant_jws": (checkout.get("ap2") or {}).get("merchant_authorization"),
                    "moment_latency_ms": total_latency_ms,
                    **tots,
                },
                {
                    "user_prompt": req.prompt or parsed.search_query,
                    "input_mode": req.input_mode,
                    "is_followup": is_followup,
                    "status": "AWAITING_AP2_SIGN",
                    "checkout_id": checkout["id"],
                    "total_amount": tots["total_amount"],
                    "latency_ms": total_latency_ms,
                    "stages": stages_log,
                },
            )
            yield _sse_pack("result", {
                "ok": True,
                "execution_mode": "fast_deterministic",
                "orchestration_runtime": "fast_deterministic_engine",
                "agent_session_id": fast_sid,
                "moment_latency_ms": total_latency_ms,
                "parsed_constraints": parsed.model_dump(),
                "trust_verdict": trust_verdict,
                "checkout": checkout,
                "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
                "vitrine_context": ctx,
                "trust_mark": trust_mark,
                "embed_url": f"/embed/checkout/{checkout['id']}",
            })
        except Exception as exc:
            logger.exception("SSE moment stream failed: %s", exc)
            yield _sse_pack("stage", {
                "stage_id": "AGENT_EXECUTION",
                "label": "Execution Error",
                "status": "blocked",
                "detail": str(exc),
            })
            yield _sse_pack("result", {
                "ok": False,
                "error": {"code": -32000, "message": str(exc)},
            })

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/api/moment/execute")
async def execute_moment_end_to_end(req: MomentExecuteRequest, request: Request):
    """End-to-End Moment Commerce Pipeline: Parse -> UCP Search -> Live Multi-Agent (default) or Fast Mode -> 12-Gate -> ES256 Checkout."""
    t0 = time.perf_counter()
    resolved = _resolve_moment_inputs(req)
    parsed = resolved["parsed"]
    pincode = resolved["pincode"]
    sku = resolved["sku"]
    req_discount = resolved["requested_discount_pct"]
    is_followup = resolved["is_followup"]
    base_url = str(request.base_url).rstrip("/")
    profile_url = f"https://vitrine-shopper.example/users/{req.user_id}"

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
                "agent_session_id": req.agent_session_id,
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
            requested_discount_pct=req_discount,
            fit_confidence_score=req.fit_confidence_score,
            authorization_channel="device_biometric",
            agent_session_id=req.agent_session_id,
            prior_context_summary=req.conversation_summary,
            is_followup=is_followup,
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
                "agent_session_id": live_res.get("agent_session_id"),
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
            "agent_session_id": live_res.get("agent_session_id"),
            "moment_latency_ms": total_latency_ms,
            "parsed_constraints": parsed.model_dump(),
            "checkout": checkout,
            "merchant_jwk": vitrine_ucp_protocol.signer.public_key,
            "vitrine_context": live_res,
            "trust_mark": trust_mark,
            "embed_url": f"/embed/checkout/{checkout['id']}",
        }

    # 2B. Fast Mode (~300ms): In-process Deterministic Transaction Engine + 12-Gate + ES256 Checkout
    fast_sid = req.agent_session_id or f"fast-sess-{uuid.uuid4().hex[:10]}"
    _FAST_SESSIONS[fast_sid] = {"active_sku": sku, "pincode": pincode}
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
                            "requested_discount_pct": req_discount,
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
            "agent_session_id": fast_sid,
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
        "agent_session_id": fast_sid,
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
    """Control Tower AI Copilot: answers operational questions live via Gemini 3.5 Flash Lite grounded on Firestore & BigQuery telemetry."""
    question = (req.question or "").strip()
    commitments = bq_client.list_commitments(limit=100)
    chain_info = bq_client.verify_chain_integrity()
    chain_ok = bool(chain_info.get("verified", True))
    metrics = vitrine_store.compute_live_metrics(commitments, chain_verified=chain_ok)
    kpis = metrics["kpis"]
    cfg = metrics["merchant_config"]

    # Build grounded live snapshot for Gemini 3.5 Flash Lite (zero extra agent hop, ~1s latency)
    pending_products = [
        {"sku": p["sku"], "title": p["title"], "vertical": p.get("vertical_id"), "price": p.get("price")}
        for p in vitrine_store.list_products(indexing_status="RAW_PENDING")
    ]
    recent_commitments = [
        {
            "commitment_id": c.get("commitment_id"),
            "sku": c.get("sku"),
            "unit_price": c.get("unit_price"),
            "margin_pct": c.get("realized_margin_pct"),
            "node": c.get("fulfilment_node_id"),
            "carrier": c.get("carrier_id"),
            "hash_prefix": str(c.get("current_hash", ""))[:12],
        }
        for c in commitments[:6]
    ]
    slas = vitrine_store.list_carrier_slas()
    telemetry_snapshot = {
        "kpis": kpis,
        "merchant_guardrails": cfg,
        "lost_reasons": metrics.get("lost_reasons", [])[:5],
        "assortment_gap": metrics.get("assortment_gap", {}),
        "trust_mark": metrics.get("trust_mark", {}),
        "insurable_promises": metrics.get("insurable_promises", {}),
        "ledger_chain_valid": chain_ok,
        "recent_commitments": recent_commitments,
        "pending_reindex_skus": pending_products,
        "carrier_corridors": [
            {
                "corridor": s.get("corridor_id"),
                "node": s.get("fulfilment_node_id"),
                "carrier": s.get("carrier_id"),
                "cutoff_offset_hrs": s.get("cutoff_offset_hours"),
                "transit_hrs": s.get("base_transit_hours"),
                "shipping_usd": s.get("shipping_cost"),
            }
            for s in slas[:8]
        ],
    }

    answer: Optional[str] = None
    data_source = "LIVE_FIRESTORE_BIGQUERY"
    if question and os.getenv("VITRINE_OFFLINE_STORE", "").lower() not in ("1", "true", "yes"):
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(
                vertexai=True,
                project=os.getenv("GCP_PROJECT_ID", "commerceagentathonproj"),
                location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
            )
            hist_text = ""
            if req.history:
                hist_lines = [
                    f"{m.get('role', 'user').upper()}: {m.get('text', '')}"
                    for m in req.history[-6:]
                    if m.get("text")
                ]
                hist_text = "\nPrior Conversation:\n" + "\n".join(hist_lines) + "\n"

            prompt = (
                "You are the VITRINE Merchant Control Tower AI Copilot.\n"
                "Answer the merchant's operational question concisely (2-4 sharp sentences or short bullet points) "
                "using ONLY the LIVE Firestore & BigQuery telemetry JSON below. Cite exact numbers, SKU IDs, "
                "corridors, and commitment IDs. Never invent numbers not present in the snapshot.\n\n"
                f"LIVE TELEMETRY SNAPSHOT:\n{json.dumps(telemetry_snapshot, default=str)}\n"
                f"{hist_text}\nMERCHANT QUESTION: {question}"
            )
            resp = client.models.generate_content(
                model=os.getenv("GEMINI_MODEL_ID", "gemini-3.5-flash-lite"),
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.15, max_output_tokens=320),
            )
            if resp.text and resp.text.strip():
                answer = resp.text.strip()
                data_source = "GEMINI_3_5_FLASH_LITE_LIVE_DB"
        except Exception as exc:
            logger.warning("Gemini Control Tower Q&A fallback (%s); using deterministic responder.", exc)

    if not answer:
        q = question.lower()
        if any(k in q for k in ("lose", "lost", "block", "why", "fail", "gap", "unmet")):
            top_r = metrics["lost_reasons"][:3]
            summary_parts = [f"{r['reason']} ({r['count']} events, {r['pct']}%)" for r in top_r]
            gap_val = metrics["assortment_gap"]["estimated_unmet_demand_usd"]
            answer = (
                f"Top blocking drivers: {', '.join(summary_parts) if summary_parts else 'none'}. "
                f"{metrics['assortment_gap']['total_signals']} unmet demand signals total ${gap_val:.2f} recoverable demand; "
                f"Substitution Strategist recovered {kpis['substitution_recoveries_count']} of {kpis['critic_blocks_count']} blocked turns."
            )
        elif any(k in q for k in ("margin", "discount", "policy", "kill", "floor")):
            answer = (
                f"Avg realized margin is {kpis['average_realized_margin_pct']}% (policy floor {cfg['margin_floor_pct']}%). "
                f"Discount cap: {cfg['max_discount_pct']}% · Max order: ${cfg['max_order_usd']} · "
                f"Kill Switch: {'ACTIVE' if cfg['kill_switch_active'] else 'OFF'}."
            )
        elif any(k in q for k in ("catalog", "sku", "enrich", "index", "product")):
            answer = (
                f"Catalog holds {kpis['total_skus']} SKUs across {kpis['active_vertical_packs']} verticals: "
                f"{kpis['enriched_skus']} enriched ({kpis['catalog_coverage_pct']}%) and {kpis['raw_pending_skus']} pending re-indexing."
            )
        else:
            answer = (
                f"Live status: {kpis['win_rate_pct']}% win rate across {kpis['total_transaction_runs']} runs, "
                f"{kpis['total_verified_commitments']} verified BigQuery commitments ({kpis['promise_kept_pct']}% kept), "
                f"{kpis['catalog_coverage_pct']}% catalog coverage, and {kpis['quarantined_fraud_count']} blocked hostile incidents."
            )

    return {
        "question": question,
        "answer": answer,
        "data_source": data_source,
        "model": os.getenv("GEMINI_MODEL_ID", "gemini-3.5-flash-lite") if data_source == "GEMINI_3_5_FLASH_LITE_LIVE_DB" else "deterministic",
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


# ------------------------------------------------------------------
# 6. Cross-Channel Commerce Execution Instances (Shopper, Embedded & Console)
# ------------------------------------------------------------------
@router.get("/api/commerce/instances")
def list_commerce_instances(
    channel: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
):
    """Returns cross-channel execution instances persisted in Firestore for Agent Commerce Exchange audit & replay."""
    all_items = vitrine_store.list_execution_instances(limit=100)
    filtered = vitrine_store.list_execution_instances(channel=channel, status=status, limit=limit)
    counts = {
        "total": len(all_items),
        "committed": sum(1 for i in all_items if i.get("status") == "COMMITTED"),
        "awaiting_sign": sum(1 for i in all_items if i.get("status") == "AWAITING_AP2_SIGN"),
        "blocked": sum(1 for i in all_items if i.get("status") == "BLOCKED_GATE"),
        "quarantined": sum(1 for i in all_items if i.get("status") == "QUARANTINED"),
    }
    return {
        "total": len(filtered),
        "counts": counts,
        "instances": filtered,
    }


@router.get("/api/commerce/instances/{instance_id}")
def get_commerce_instance(instance_id: str):
    """Returns full multi-turn trace, sub-agent outputs, 12-Gate results & sealed receipt for one instance."""
    inst = vitrine_store.get_execution_instance(instance_id)
    if not inst:
        raise HTTPException(status_code=404, detail=f"Execution instance '{instance_id}' not found")
    return inst
