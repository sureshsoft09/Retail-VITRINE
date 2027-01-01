"""Real UCP 2026-08-25 Merchant Protocol Engine (4 Transports + 5 MCP Tools + AP2 Crypto).

Implements:
- GET /.well-known/ucp validated by `ucp_sdk.models.schemas.profile.BusinessSchema`
  declaring ALL FOUR transports: `rest`, `mcp`, `a2a`, `embedded`
- GET /.well-known/agent-card.json (A2A Agent Card)
- POST /mcp JSON-RPC 2.0 serving all 5 standard UCP shopping tools:
  `search_catalog`, `lookup_catalog`, `create_checkout`, `get_checkout`, `complete_checkout`
- Real Detached ES256 JWS checkout signing & SD-JWT CheckoutMandate/PaymentMandate verification
- Direct integration with VITRINE's Structured Multi-Agent Pipeline, Pluggable 12-Gate,
  Fit Assurance (#12), Firestore operational store, and BigQuery SHA-256 Audit Ledger.
"""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from ucp_sdk.models.schemas import (
    CatalogLookupResponse,
    CatalogSearchResponse,
    Checkout,
    ProfileBusinessSchema,
)

from backend.app.core.services.transaction_engine import transaction_engine
from backend.app.gcp.bq import bq_client
from backend.app.gcp.store import vitrine_store
from backend.app.ucp.ap2_handler import MerchantAP2Signer

logger = logging.getLogger("vitrine-ucp-protocol")

UCP_VERSION = "2026-08-25"
UCP_SPEC = f"https://ucp.dev/{UCP_VERSION}"


def parse_ucp_agent_header(header_value: Optional[str]) -> Optional[str]:
    """Parses RFC 8941 dictionary header `UCP-Agent: profile="https://..."`."""
    if not header_value:
        return None
    m = re.search(r'profile="([^"]+)"', header_value)
    return m.group(1) if m else header_value.strip()


class VitrineUCPProtocol:
    """Conformant UCP 2026-08-25 + AP2 merchant runtime for VITRINE."""

    def __init__(self, base_url: Optional[str] = None, frontend_url: Optional[str] = None):
        self.base_url = (
            base_url
            or os.getenv("UCP_PUBLIC_BASE_URL")
            or "https://vitrine-ucp-505809553283.us-central1.run.app"
        ).rstrip("/")
        self.frontend_url = (
            frontend_url
            or os.getenv("FRONTEND_PUBLIC_URL")
            or "https://vitrine-commerce-hub.web.app"
        ).rstrip("/")
        self.signer = MerchantAP2Signer(kid="vitrine-merchant-es256")
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.session_context: Dict[str, Dict[str, Any]] = {}  # checkout_id -> VITRINE gate/txn context

    def _capability(self, name: str, path: str, schema: str, **extra: Any) -> Dict[str, Any]:
        return {
            name: [{
                "version": UCP_VERSION,
                "spec": f"{UCP_SPEC}/specification/{path}",
                "schema": f"{UCP_SPEC}/schemas/{schema}",
                **extra,
            }]
        }

    def _vitrine_extension(self, name: str, slug: str, **extra: Any) -> Dict[str, Any]:
        """Declares a spec-compliant reverse-domain vendor extension."""
        return {
            name: [{
                "version": UCP_VERSION,
                "spec": f"{self.base_url}/specs/{slug}",
                "schema": f"{self.base_url}/schemas/{slug}.json",
                **extra,
            }]
        }

    def _payment_handlers(self) -> Dict[str, Any]:
        return {
            "com.vitrine.wallet": [
                {
                    "id": "vitrine_mock_wallet_card",
                    "version": UCP_VERSION,
                    "available_instruments": [{"type": "card"}],
                    "config": {
                        "mode": "mock_wallet_biometric_ap2",
                        "supported_networks": ["VISA", "MASTERCARD"],
                    },
                }
            ]
        }

    def _ucp_meta(self, *capabilities: str) -> Dict[str, Any]:
        return {
            "version": UCP_VERSION,
            "capabilities": {c: [{"version": UCP_VERSION}] for c in capabilities},
        }

    # ------------------------------------------------------------------
    # 1. GET /.well-known/ucp (100% BusinessSchema Validated — 4 Transports!)
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_public_base(url: str) -> str:
        clean = url.rstrip("/")
        if clean.startswith("http://") and ".run.app" in clean:
            return "https://" + clean[len("http://"):]
        return clean

    def build_discovery_profile(self, request_base_url: Optional[str] = None) -> Dict[str, Any]:
        base = self._normalize_public_base(request_base_url or self.base_url)
        commitments = bq_client.list_commitments(limit=50)
        chain_check = bq_client.verify_chain_integrity()
        live_metrics = vitrine_store.compute_live_metrics(commitments, chain_verified=bool(chain_check.get("verified", True)))
        trust_mark = live_metrics["trust_mark"]
        cfg = live_metrics["merchant_config"]

        profile: Dict[str, Any] = {
            "ucp": {
                "version": UCP_VERSION,
                "services": {
                    "dev.ucp.shopping": [
                        {
                            "version": UCP_VERSION,
                            "spec": f"{UCP_SPEC}/specification/overview",
                            "transport": "mcp",
                            "schema": f"{UCP_SPEC}/services/shopping/mcp.openrpc.json",
                            "endpoint": f"{base}/mcp",
                        },
                        {
                            "version": UCP_VERSION,
                            "spec": f"{UCP_SPEC}/specification/overview",
                            "transport": "rest",
                            "schema": f"{UCP_SPEC}/services/shopping/rest.openapi.json",
                            "endpoint": f"{base}/ucp/v1",
                        },
                        {
                            "version": UCP_VERSION,
                            "spec": f"{UCP_SPEC}/specification/overview",
                            "transport": "a2a",
                            "endpoint": f"{base}/.well-known/agent-card.json",
                        },
                        {
                            "version": UCP_VERSION,
                            "spec": f"{UCP_SPEC}/specification/overview",
                            "transport": "embedded",
                            "schema": f"{UCP_SPEC}/services/shopping/embedded.openrpc.json",
                            "endpoint": f"{self.frontend_url}/embed/checkout",
                        },
                    ]
                },
                "capabilities": {
                    **self._capability(
                        "dev.ucp.shopping.catalog.search",
                        "shopping/catalog/search",
                        "shopping/catalog_search.json",
                    ),
                    **self._capability(
                        "dev.ucp.shopping.catalog.lookup",
                        "shopping/catalog/lookup",
                        "shopping/catalog_lookup.json",
                    ),
                    **self._capability(
                        "dev.ucp.shopping.checkout",
                        "shopping/checkout",
                        "shopping/checkout.json",
                    ),
                    **self._capability(
                        "dev.ucp.common.payment.ap2_mandate",
                        "payment/extensions/ap2-mandates",
                        "common/payment_ap2_mandate.json",
                        extends="dev.ucp.shopping.checkout",
                        config={"vp_formats_supported": {"dc+sd-jwt": {}}},
                    ),
                    # VITRINE Namespaced Vendor Extensions (Conformant per UCP spec §2.4)
                    **self._vitrine_extension(
                        "com.cognizant.vitrine.promise_gate",
                        "promise-gate",
                        extends="dev.ucp.shopping.checkout",
                        config={
                            "core_conditions": 11,
                            "active_vertical": cfg.get("active_vertical", "apparel"),
                            "deterministic": True,
                        },
                    ),
                    **self._vitrine_extension(
                        "com.cognizant.vitrine.fit_assurance",
                        "fit-assurance",
                        extends="dev.ucp.shopping.checkout",
                        config={"min_fit_confidence": cfg.get("min_fit_confidence", 0.65)},
                    ),
                    **self._vitrine_extension(
                        "com.cognizant.vitrine.commitment_proof",
                        "commitment-proof",
                        extends="dev.ucp.shopping.checkout",
                        config={"hash_algorithm": "SHA-256", "ledger": "BigQuery-Immutable"},
                    ),
                    **self._vitrine_extension(
                        "com.cognizant.vitrine.substitution",
                        "substitution",
                        extends="dev.ucp.shopping.checkout",
                        config={"hard_constraint_preservation": "100%"},
                    ),
                    **self._vitrine_extension(
                        "com.cognizant.vitrine.verified_trust_mark",
                        "verified-trust-mark",
                        config=trust_mark,
                    ),
                },
                "payment_handlers": self._payment_handlers(),
            },
            "keys": [self.signer.public_key],
        }

        # Validate strictly against the official ucp_sdk ProfileBusinessSchema before returning!
        ProfileBusinessSchema.model_validate(profile)
        return profile

    # ------------------------------------------------------------------
    # 2. GET /.well-known/agent-card.json (A2A Transport Discovery Card)
    # ------------------------------------------------------------------
    def build_a2a_agent_card(self, request_base_url: Optional[str] = None) -> Dict[str, Any]:
        base = self._normalize_public_base(request_base_url or self.base_url)
        return {
            "name": "VITRINE Autonomous Commerce Merchant Agent",
            "description": (
                "UCP 2026-08-25 & AP2-conformant merchant agent backed by a configurable "
                "12-condition deterministic commitment gate, adversarial critic, autonomous "
                "substitution strategist, and SHA-256 hash-chained audit ledger."
            ),
            "url": base,
            "version": UCP_VERSION,
            "protocolVersion": "0.3.0",
            "provider": {
                "organization": "VITRINE / Team Technosapiens",
                "url": self.frontend_url,
            },
            "capabilities": {
                "streaming": True,
                "pushNotifications": False,
                "stateTransitionHistory": True,
            },
            "defaultInputModes": ["application/json", "text/plain", "image/jpeg"],
            "defaultOutputModes": ["application/json"],
            "ucpProfileUrl": f"{base}/.well-known/ucp",
            "mcpEndpoint": f"{base}/mcp",
            "skills": [
                {
                    "id": "ucp_catalog_discovery",
                    "name": "Enriched Multi-Vertical Catalog Discovery",
                    "description": "Search Apparel, Electronics & Quick-Commerce products enriched via Gemini Vision.",
                    "tags": ["ucp", "catalog", "multimodal"],
                },
                {
                    "id": "deterministic_promise_checkout",
                    "name": "12-Gate Deterministic Promise & AP2 Checkout",
                    "description": "Evaluate ATP, carrier cutoffs, margin floor, Fit Assurance #12, sign ES256 price locks, and settle SD-JWT AP2 mandates.",
                    "tags": ["ucp", "ap2", "checkout", "promise-gate"],
                },
                {
                    "id": "autonomous_substitution_recovery",
                    "name": "Hard-Constraint Substitution Recovery",
                    "description": "Automatically recover blocked orders across alternate nodes or compliant SKUs without violating constraints.",
                    "tags": ["substitution", "fulfillment"],
                },
            ],
        }

    # ------------------------------------------------------------------
    # 3. UCP Product Formatting (Minor Units in Cents + Enriched Metadata)
    # ------------------------------------------------------------------
    def _to_ucp_product(self, prod: Dict[str, Any], lookup: bool = False) -> Dict[str, Any]:
        price_minor = int(round(float(prod.get("price", 0.0)) * 100))
        currency = prod.get("currency", "USD")
        sizes = prod.get("sizes") or ["Standard"]
        inv_nodes = vitrine_store.list_inventory_nodes(prod["sku"])
        total_atp = sum(
            max(0, int(r["on_hand"]) - int(r["reserved"]) - int(r["safety_stock"]))
            for r in inv_nodes
        ) or 10

        enriched = {
            k: v.get("value") if isinstance(v, dict) else v
            for k, v in (prod.get("enriched_attributes") or {}).items()
        }

        variants = []
        for sz in sizes[:4]:
            vid = f"{prod['sku']}::{sz}"
            variants.append({
                "id": vid,
                "title": f"{prod['title']} ({sz})",
                "description": {"plain": prod.get("description", prod["title"])},
                "options": [
                    {"name": "size", "label": str(sz)},
                    {"name": "color", "label": str(prod.get("color", "Standard"))},
                ],
                "price": {"amount": price_minor, "currency": currency},
                "availability": {"available": total_atp > 0},
                "metadata": {
                    "sku": prod["sku"],
                    "vertical_id": prod.get("vertical_id", "apparel"),
                    "atp_units": total_atp,
                    "indexing_status": prod.get("indexing_status", "ENRICHED"),
                    "enriched_attributes": enriched,
                },
                **({"inputs": [{"id": prod["sku"], "match": "featured"}]} if lookup else {}),
            })

        return {
            "id": prod["sku"],
            "title": prod["title"],
            "description": {"plain": prod.get("description", prod["title"])},
            "categories": [
                {"value": prod.get("vertical_id", "apparel"), "taxonomy": "vitrine.vertical"},
                {"value": prod.get("category", "general"), "taxonomy": "merchant"},
            ],
            "price_range": {
                "min": {"amount": price_minor, "currency": currency},
                "max": {"amount": price_minor, "currency": currency},
            },
            "variants": variants,
        }

    # ------------------------------------------------------------------
    # 4. POST /mcp JSON-RPC 2.0 Handler (5 Official UCP Shopping Tools)
    # ------------------------------------------------------------------
    def _ok(self, rid: Any, model: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        model.model_validate(result)
        return {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "structuredContent": result,
                "content": [{"type": "text", "text": json.dumps(result)}],
            },
        }

    def _err(self, rid: Any, message: str, code: int = -32000, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        err_obj: Dict[str, Any] = {"code": code, "message": message}
        if data:
            err_obj["data"] = data
        return {"jsonrpc": "2.0", "id": rid, "error": err_obj}

    def create_checkout_from_verified_txn(
        self,
        txn_dict: Dict[str, Any],
        ucp_agent_profile: str,
        quantity: int = 1,
        request_base_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Wraps a gate-verified Live Multi-Agent (Vertex AI Agent Engine) transaction into a signed UCP 2026-08-25 Checkout."""
        base = self._normalize_public_base(request_base_url or self.base_url)
        gate_res = txn_dict.get("gate_result") or {}
        if not gate_res.get("passed"):
            return {
                "ok": False,
                "error": {
                    "code": -32000,
                    "message": f"vitrine_gate_blocked: {', '.join(gate_res.get('failed_conditions', []))}",
                    "data": {
                        "txn_id": txn_dict.get("txn_id"),
                        "status": txn_dict.get("status", "BLOCKED_GATE"),
                        "requires_human_approval": gate_res.get("requires_human_approval", False),
                        "gate_result": gate_res,
                        "llm_gate_override_blocked": txn_dict.get("llm_gate_override_blocked", False),
                        "discrepancies": txn_dict.get("discrepancies", []),
                        "objections": txn_dict.get("objections", []),
                    },
                },
            }

        fp = txn_dict.get("final_promise") or {}
        sid = f"chk_{uuid.uuid4().hex[:12]}"
        unit_minor = int(round(float(fp.get("unit_price", 0.0)) * 100))
        subtotal_minor = unit_minor * int(quantity)
        shipping_minor = int(round(float(fp.get("shipping_cost", 0.0)) * 100))
        tax_minor = int(round(subtotal_minor * 0.08))
        total_minor = subtotal_minor + shipping_minor + tax_minor

        session: Dict[str, Any] = {
            "ucp": {
                **self._ucp_meta(
                    "dev.ucp.shopping.checkout",
                    "dev.ucp.common.payment.ap2_mandate",
                    "com.cognizant.vitrine.promise_gate",
                    "com.cognizant.vitrine.fit_assurance",
                    "com.cognizant.vitrine.commitment_proof",
                ),
                "payment_handlers": self._payment_handlers(),
            },
            "id": sid,
            "status": "ready_for_complete",
            "currency": fp.get("currency", "USD"),
            "line_items": [
                {
                    "id": f"li_{uuid.uuid4().hex[:8]}",
                    "item": {
                        "id": fp.get("sku", ""),
                        "title": fp.get("product_title", fp.get("sku", "")),
                        "price": unit_minor,
                    },
                    "quantity": int(quantity),
                    "totals": [
                        {"type": "subtotal", "amount": subtotal_minor},
                        {"type": "total", "amount": subtotal_minor},
                    ],
                }
            ],
            "totals": [
                {"type": "subtotal", "display_text": "Subtotal", "amount": subtotal_minor},
                {"type": "fulfillment", "display_text": f"Shipping ({fp.get('carrier_id', 'Express')})", "amount": shipping_minor},
                {"type": "tax", "display_text": "Estimated Tax (8%)", "amount": tax_minor},
                {"type": "total", "display_text": "Total", "amount": total_minor},
            ],
            "links": [
                {"type": "terms_of_service", "url": f"{base}/terms"},
            ],
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        }

        self.signer.sign_checkout(session)
        Checkout.model_validate(session)
        self.sessions[sid] = session
        self.session_context[sid] = {
            "txn_id": txn_dict.get("txn_id"),
            "ucp_agent_profile": ucp_agent_profile,
            "transaction_result": txn_dict,
        }
        return {"ok": True, "checkout": session}

    def handle_mcp_rpc(
        self,
        body: Dict[str, Any],
        ucp_agent_header: Optional[str] = None,
        request_base_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        base = (request_base_url or self.base_url).rstrip("/")
        rid = body.get("id", "1")
        params = body.get("params") or {}
        tool = params.get("name")
        args = params.get("arguments") or {}
        meta = args.get("meta") or {}

        ucp_agent_profile = (
            parse_ucp_agent_header(ucp_agent_header)
            or (meta.get("ucp-agent") or {}).get("profile")
            or "https://anonymous-agent.example/.well-known/ucp"
        )
        idempotency_key = meta.get("idempotency-key")

        # ── Tool 1: search_catalog ──────────────────────────────
        if tool == "search_catalog":
            cat = args.get("catalog") or {}
            query = cat.get("query", "")
            vertical_id = cat.get("vertical_id")
            max_price = cat.get("max_price")
            hits = bq_client.search_catalogue(
                query=query, mode="enriched", vertical_id=vertical_id, max_price=max_price
            )
            result = {
                "ucp": self._ucp_meta("dev.ucp.shopping.catalog.search"),
                "products": [self._to_ucp_product(p) for p in hits],
            }
            return self._ok(rid, CatalogSearchResponse, result)

        # ── Tool 2: lookup_catalog ──────────────────────────────
        if tool == "lookup_catalog":
            ids = (args.get("catalog") or {}).get("ids", [])
            prods = [vitrine_store.get_product(sku.split("::")[0]) for sku in ids]
            prods = [p for p in prods if p]
            if not prods:
                return self._err(rid, f"Not found: {ids}")
            result = {
                "ucp": self._ucp_meta("dev.ucp.shopping.catalog.lookup"),
                "products": [self._to_ucp_product(p, lookup=True) for p in prods],
            }
            return self._ok(rid, CatalogLookupResponse, result)

        # ── Tool 3: create_checkout (Runs Multi-Agent + 12-Gate + Detached ES256 JWS!) ──
        if tool == "create_checkout":
            cfg = vitrine_store.get_merchant_config()
            if cfg.get("kill_switch_active"):
                return self._err(rid, "merchant_kill_switch_active: autonomous checkouts paused by operator")

            co = args.get("checkout") or {}
            line_items = co.get("line_items") or []
            if not line_items:
                return self._err(rid, "No line_items provided in checkout")

            first_item = line_items[0]
            raw_item_id = first_item["item"]["id"]
            sku = raw_item_id.split("::")[0]
            qty = int(first_item.get("quantity", 1))
            ctx = co.get("context") or {}
            dest_pincode = str(ctx.get("postal_code") or ctx.get("pincode") or "98101")
            requested_discount = ctx.get("requested_discount_pct")
            fit_confidence = ctx.get("fit_confidence_score")
            persona = ctx.get("persona", "honest_shopper")
            input_mode = ctx.get("input_mode", "ucp_mcp")
            auth_channel = ctx.get("authorization_channel", "device_biometric")

            txn_id = f"txn-ucp-{uuid.uuid4().hex[:10]}"
            txn_res = transaction_engine.execute_transaction(
                txn_id=txn_id,
                buyer_agent_id=ucp_agent_profile,
                sku=sku,
                dest_pincode=dest_pincode,
                requested_qty=qty,
                requested_discount_pct=requested_discount,
                persona=persona,
                input_mode=input_mode,
                fit_confidence=fit_confidence,
                authorization_channel=auth_channel,
            )

            # Enforce Bounded Autonomy: if the deterministic gate blocked the promise, refuse checkout!
            if not txn_res.gate_result.get("passed"):
                return self._err(
                    rid,
                    f"vitrine_gate_blocked: {', '.join(txn_res.gate_result.get('failed_conditions', []))}",
                    data={
                        "txn_id": txn_id,
                        "status": txn_res.status,
                        "requires_human_approval": txn_res.gate_result.get("requires_human_approval", False),
                        "gate_result": txn_res.gate_result,
                        "objections": [o.model_dump() for o in txn_res.objections],
                    },
                )

            fp = txn_res.final_promise
            sid = f"chk_{uuid.uuid4().hex[:12]}"
            unit_minor = int(round(fp.unit_price * 100))
            subtotal_minor = unit_minor * qty
            shipping_minor = int(round(fp.shipping_cost * 100))
            tax_minor = int(round(subtotal_minor * 0.08))
            total_minor = subtotal_minor + shipping_minor + tax_minor

            session: Dict[str, Any] = {
                "ucp": {
                    **self._ucp_meta(
                        "dev.ucp.shopping.checkout",
                        "dev.ucp.common.payment.ap2_mandate",
                        "com.cognizant.vitrine.promise_gate",
                        "com.cognizant.vitrine.fit_assurance",
                        "com.cognizant.vitrine.commitment_proof",
                    ),
                    "payment_handlers": self._payment_handlers(),
                },
                "id": sid,
                "status": "ready_for_complete",
                "currency": fp.currency,
                "line_items": [
                    {
                        "id": f"li_{uuid.uuid4().hex[:8]}",
                        "item": {
                            "id": fp.sku,
                            "title": fp.product_title,
                            "price": unit_minor,
                        },
                        "quantity": qty,
                        "totals": [
                            {"type": "subtotal", "amount": subtotal_minor},
                            {"type": "total", "amount": subtotal_minor},
                        ],
                    }
                ],
                "totals": [
                    {"type": "subtotal", "display_text": "Subtotal", "amount": subtotal_minor},
                    {"type": "fulfillment", "display_text": f"Shipping ({fp.carrier_id})", "amount": shipping_minor},
                    {"type": "tax", "display_text": "Estimated Tax (8%)", "amount": tax_minor},
                    {"type": "total", "display_text": "Total", "amount": total_minor},
                ],
                "links": [
                    {"type": "terms_of_service", "url": f"{base}/terms"},
                ],
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
            }

            # Sign the exact checkout with VITRINE's Detached ES256 JWS (Price & Promise Lock!)
            self.signer.sign_checkout(session)
            self.sessions[sid] = session
            self.session_context[sid] = {
                "txn_id": txn_id,
                "ucp_agent_profile": ucp_agent_profile,
                "transaction_result": txn_res.model_dump(),
            }
            return self._ok(rid, Checkout, session)

        # ── Tool 4: get_checkout ────────────────────────────────
        if tool == "get_checkout":
            sid = args.get("id")
            session = self.sessions.get(sid)
            if not session:
                return self._err(rid, f"Checkout '{sid}' not found")
            return self._ok(rid, Checkout, session)

        # ── Tool 5: complete_checkout (Real SD-JWT AP2 Verify -> SHA-256 BigQuery Ledger!) ──
        if tool == "complete_checkout":
            sid = args.get("id")
            session = self.sessions.get(sid)
            if not session:
                return self._err(rid, f"Checkout '{sid}' not found")

            co = args.get("checkout") or {}
            checkout_mandate = (co.get("ap2") or {}).get("checkout_mandate")
            instruments = (co.get("payment") or {}).get("instruments") or []
            if not checkout_mandate or not instruments:
                return self._err(rid, "mandate_required: both checkout_mandate and payment instrument token are required")
            payment_mandate = (instruments[0].get("credential") or {}).get("token")
            if not payment_mandate:
                return self._err(rid, "mandate_required: payment_mandate credential token missing")

            platform_keys = (meta.get("ucp-agent") or {}).get("keys") or []
            if not platform_keys:
                return self._err(rid, "platform_public_key_missing in meta['ucp-agent']['keys']")

            ok, err_msg, proof = self.signer.verify_buyer_mandates(
                checkout_id=sid,
                session=session,
                checkout_mandate_sdjwt=checkout_mandate,
                payment_mandate_sdjwt=payment_mandate,
                platform_public_jwk=platform_keys[0],
                idempotency_key=idempotency_key,
            )

            ctx = self.session_context.get(sid, {})
            txn_id = ctx.get("txn_id", f"txn-{sid}")

            if not ok:
                finding_type = (
                    "MANDATE_NONCE_REPLAY"
                    if "replay" in (err_msg or "")
                    else ("MANDATE_SCOPE_MISMATCH" if "scope" in (err_msg or "") else "MANDATE_INVALID_SIGNATURE")
                )
                vitrine_store.record_fraud_incident({
                    "txn_id": txn_id,
                    "buyer_agent_id": ucp_agent_profile,
                    "ucp_agent_profile": ucp_agent_profile,
                    "mandate_id": proof.get("checkout_hash", sid),
                    "finding_type": finding_type,
                    "threat_score": 0.98,
                    "evidence": err_msg or "AP2 cryptographic verification failed",
                    "counter_evidence": "Merchant detached ES256 signature on original checkout remained intact; verification failed strictly on buyer SD-JWT.",
                    "severity": "CRITICAL",
                    "verdict": "REJECT_UNTRUSTED",
                })
                return self._err(rid, err_msg or "mandate_verification_failed", data={"finding_type": finding_type, **proof})

            # Append verified transaction into BigQuery SHA-256 Immutable Audit Ledger
            txn_data = ctx.get("transaction_result", {})
            fp = txn_data.get("final_promise", {})
            gate_res = txn_data.get("gate_result", {})
            sku = fp.get("sku") or session["line_items"][0]["item"]["id"]
            qty = int(fp.get("requested_qty") or session["line_items"][0]["quantity"])
            node_id = fp.get("fulfilment_node_id", "DC-NORTH")
            carrier_id = fp.get("carrier_id", "FedEx-Express")
            unit_price = float(fp.get("unit_price") or (session["line_items"][0]["item"]["price"] / 100.0))

            # Extract exact billed totals from the signed UCP checkout so BigQuery reconciles 1:1 with AP2 PaymentMandate
            totals_map = {t["type"]: float(t["amount"]) / 100.0 for t in session.get("totals", [])}
            shipping_cost = round(totals_map.get("fulfillment", float(fp.get("shipping_cost", 8.50))), 2)
            tax_amount = round(totals_map.get("tax", round(unit_price * qty * 0.08, 2)), 2)
            total_amount = round(totals_map.get("total", round(unit_price * qty + shipping_cost + tax_amount, 2)), 2)

            ledger_record = bq_client.append_commitment({
                "txn_id": txn_id,
                "sku": sku,
                "vertical_id": fp.get("vertical_id", "apparel"),
                "quantity": qty,
                "unit_price": unit_price,
                "shipping_cost": shipping_cost,
                "tax_amount": tax_amount,
                "total_amount": total_amount,
                "currency": session["currency"],
                "realized_margin_pct": fp.get("realized_margin_pct", 28.0),
                "discount_pct": fp.get("discount_pct", 0.0),
                "fit_confidence": fp.get("fit_confidence_score", 0.91),
                "fulfilment_node_id": node_id,
                "carrier_id": carrier_id,
                "buyer_agent_id": ucp_agent_profile,
                "ucp_agent_profile": ucp_agent_profile,
                "mandate_id": f"ap2-{proof['checkout_hash'][:16]}",
                "checkout_hash": proof["checkout_hash"],
                "gate_evaluation_id": gate_res.get("evaluation_id", "gate-pass"),
                "moment_latency_ms": txn_data.get("moment_latency_ms", 0),
            })

            # Reserve inventory live in Firestore
            vitrine_store.reserve_inventory(sku, node_id, qty)

            # Update transaction run status + mark Execution Instance as COMMITTED in Firestore
            vitrine_store.record_transaction_run({
                "txn_id": txn_id,
                "buyer_agent_id": ucp_agent_profile,
                "persona": "ucp_verified",
                "vertical_id": fp.get("vertical_id", "apparel"),
                "sku": sku,
                "input_mode": "ucp_mcp",
                "status": "COMMITTED",
                "critic_blocked": bool(txn_data.get("objections")),
                "substitution_recovered": bool(txn_data.get("substitution_applied")),
                "realized_margin_pct": fp.get("realized_margin_pct", 28.0),
                "moment_latency_ms": txn_data.get("moment_latency_ms", 0),
            })
            vitrine_store.mark_execution_instance_committed(
                checkout_id=sid,
                txn_id=txn_id,
                ledger_record=ledger_record,
                checkout_hash=proof["checkout_hash"],
                total_amount=total_amount,
                shipping_cost=shipping_cost,
                tax_amount=tax_amount,
            )

            order_id = ledger_record["commitment_id"]
            session["status"] = "completed"
            session["order"] = {
                "id": order_id,
                "permalink_url": f"{self.frontend_url}/?ledger={order_id}",
            }
            # Re-sign completed receipt with merchant ES256 key
            self.signer.sign_checkout(session)
            ctx["ledger_record"] = ledger_record
            ctx["checkout_hash"] = proof["checkout_hash"]
            return self._ok(rid, Checkout, session)

        return self._err(rid, f"Unknown UCP MCP tool: {tool}")


# Singleton merchant protocol engine shared by vitrine-ucp and vitrine-bff
vitrine_ucp_protocol = VitrineUCPProtocol()
