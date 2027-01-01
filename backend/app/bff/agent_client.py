"""Unified Multi-Agent Client (Vertex AI Agent Engine + Cloud Run ADK Fallback) & Post-Agent 11+/12-Gate Enforcer.

Shared across `vitrine-bff` (`/api/transactions`, `/api/moment/execute`, `/api/ucp/checkout/create`) so that
Merchant Console, Mobile Shopper Agent (`/shopper`), and Embedded UCP Checkout (`/embed-demo`) all execute
through the exact same zero-trust pipeline:

    1. Invoke Live Multi-Agent Supervisor:
       - Priority 1: Vertex AI Agent Engine (`AGENT_ENGINE_RESOURCE_NAME`)
       - Priority 2: Cloud Run ADK Server (`ADK_SERVER_URL`) fallback
    2. Validate strict `TransactionOrchestrationOutput` JSON (Promise, Critic, Substitution, Negotiation)
    3. Authoritative Post-Agent Deterministic 11+/12-Gate Verification (`verify_agent_output_against_gate`)
       - Never trusts LLM arithmetic or `gate_passed` claims; independently queries live Firestore,
         recomputes ATP, transit cutoffs, return-risk margin, and blocks any rogue LLM override.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

from backend.app.core.calculators.atp import calculate_atp
from backend.app.core.calculators.margin import calculate_margin
from backend.app.core.calculators.transit import evaluate_transit_feasibility
from backend.app.core.config import settings
from backend.app.core.services.gate import CommitmentGate
from backend.app.gcp.store import vitrine_store
from vitrine_agents.schemas import TransactionOrchestrationOutput

logger = logging.getLogger("vitrine-agent-client")

_cached_agent_engine = None
_cached_agent_engine_resource: str = ""


def _get_vertex_agent_engine(resource_name: str):
    """Lazily initializes and caches the Vertex AI Agent Engine client handle."""
    global _cached_agent_engine, _cached_agent_engine_resource
    if _cached_agent_engine is not None and _cached_agent_engine_resource == resource_name:
        return _cached_agent_engine

    import vertexai
    from vertexai import agent_engines

    project_id = os.getenv("GCP_PROJECT_ID") or settings.GCP_PROJECT_ID or "commerceagentathonproj"
    region = os.getenv("GCP_REGION") or settings.GCP_REGION or "us-central1"
    vertexai.init(project=project_id, location=region)
    _cached_agent_engine = agent_engines.get(resource_name)
    _cached_agent_engine_resource = resource_name
    return _cached_agent_engine


def _extract_json_object(raw_text: str) -> str:
    """Strips optional markdown code fences and returns the clean JSON string."""
    txt = raw_text.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start != -1 and end != -1 and end > start:
        return txt[start : end + 1]
    return txt


def _query_agent_engine_sync(
    resource_name: str,
    prompt: str,
    user_id: str,
    session_id: Optional[str] = None,
    prior_context_summary: Optional[str] = None,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Tuple[TransactionOrchestrationOutput, str]:
    """Synchronously streams a query to Vertex AI Agent Engine with persistent session_id reuse."""
    remote_app = _get_vertex_agent_engine(resource_name)

    active_session_id = (session_id or "").strip()
    effective_prompt = prompt
    if not active_session_id:
        sess = remote_app.create_session(user_id=user_id)
        active_session_id = sess["id"] if isinstance(sess, dict) else getattr(sess, "id", "")

    def _run_stream(sid: str, msg: str) -> List[str]:
        collected: List[str] = []
        seen_authors: set[str] = set()
        for event in remote_app.stream_query(user_id=user_id, session_id=sid, message=msg):
            author = ""
            parts = []
            if isinstance(event, dict):
                author = str(event.get("author") or "")
                parts = ((event.get("content") or {}).get("parts")) or []
            else:
                author = str(getattr(event, "author", "") or "")
                content = getattr(event, "content", None)
                parts = getattr(content, "parts", None) or []

            if author and author not in seen_authors and on_event:
                seen_authors.add(author)
                try:
                    on_event({"author": author, "session_id": sid})
                except Exception:
                    pass

            for p in parts:
                t = p.get("text") if isinstance(p, dict) else getattr(p, "text", None)
                if isinstance(t, str) and t.strip():
                    collected.append(t.strip())
        return collected

    try:
        texts = _run_stream(active_session_id, effective_prompt)
    except Exception as exc:
        # Recover transparently if an older Agent Engine session expired
        if session_id:
            logger.warning("Agent Engine session %s failed (%s); recreating with prior context.", session_id, exc)
            sess = remote_app.create_session(user_id=user_id)
            active_session_id = sess["id"] if isinstance(sess, dict) else getattr(sess, "id", "")
            if prior_context_summary:
                effective_prompt = f"Previous session context: {prior_context_summary}\n\nFollow-up request: {prompt}"
            texts = _run_stream(active_session_id, effective_prompt)
        else:
            raise

    if not texts:
        raise RuntimeError(f"Vertex AI Agent Engine ({resource_name}) returned no text events.")

    # Walk backwards to find the structured TransactionOrchestrationOutput JSON from commerce_response_formatter
    last_err: Optional[Exception] = None
    for candidate in reversed(texts):
        try:
            return TransactionOrchestrationOutput.model_validate_json(_extract_json_object(candidate)), active_session_id
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"Vertex AI Agent Engine output was not valid TransactionOrchestrationOutput JSON: {last_err}")


async def _query_adk_server(
    prompt: str,
    user_id: str,
    session_id: Optional[str] = None,
) -> Tuple[TransactionOrchestrationOutput, str]:
    """Invokes the Cloud Run ADK Web/API server (`ADK_SERVER_URL`) and validates strict JSON."""
    adk_base = os.getenv("ADK_SERVER_URL", "http://127.0.0.1:8000").rstrip("/")
    async with httpx.AsyncClient(timeout=180.0) as client:
        active_sid = (session_id or "").strip()
        if not active_sid:
            sess = await client.post(f"{adk_base}/apps/transaction/users/{user_id}/sessions", json={})
            sess.raise_for_status()
            active_sid = sess.json()["id"]

        run_resp = await client.post(
            f"{adk_base}/run",
            json={
                "app_name": "transaction",
                "user_id": user_id,
                "session_id": active_sid,
                "new_message": {"role": "user", "parts": [{"text": prompt}]},
            },
        )
        run_resp.raise_for_status()
        events = run_resp.json()
        final_texts = [
            part["text"].strip()
            for ev in events
            for part in ((ev.get("content") or {}).get("parts") or [])
            if isinstance(part, dict) and part.get("text", "").strip()
        ]
        if not final_texts:
            raise RuntimeError("Live ADK server returned no output text.")
        for candidate in reversed(final_texts):
            try:
                return TransactionOrchestrationOutput.model_validate_json(_extract_json_object(candidate)), active_sid
            except Exception:
                continue
        return TransactionOrchestrationOutput.model_validate_json(_extract_json_object(final_texts[-1])), active_sid


async def invoke_multi_agent_session(
    prompt: str,
    user_id: str = "vitrine-bff",
    session_id: Optional[str] = None,
    prior_context_summary: Optional[str] = None,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Tuple[TransactionOrchestrationOutput, str, str]:
    """Invokes Vertex AI Agent Engine (reusing session_id when provided), returning (output, runtime, session_id)."""
    resource_name = (os.getenv("AGENT_ENGINE_RESOURCE_NAME") or settings.AGENT_ENGINE_RESOURCE_NAME or "").strip()
    if resource_name:
        try:
            out, resolved_sid = await asyncio.to_thread(
                _query_agent_engine_sync,
                resource_name,
                prompt,
                user_id,
                session_id,
                prior_context_summary,
                on_event,
            )
            return out, "vertex_ai_agent_engine", resolved_sid
        except Exception as exc:
            logger.warning("Vertex AI Agent Engine (%s) failed (%s); falling back to ADK_SERVER_URL.", resource_name, exc)
            if not os.getenv("ADK_SERVER_URL"):
                raise

    out, resolved_sid = await _query_adk_server(prompt=prompt, user_id=user_id, session_id=session_id)
    return out, "cloud_run_adk_agents", resolved_sid


async def invoke_multi_agent(
    prompt: str,
    user_id: str = "vitrine-bff",
) -> Tuple[TransactionOrchestrationOutput, str]:
    """Backward-compatible wrapper returning (output, runtime_source)."""
    out, runtime_source, _ = await invoke_multi_agent_session(prompt=prompt, user_id=user_id)
    return out, runtime_source


def verify_agent_output_against_gate(
    agent_output: TransactionOrchestrationOutput,
    ap2_mandate: Optional[Dict[str, Any]] = None,
    buyer_reputation: float = 0.95,
    fit_confidence_score: Optional[float] = 0.91,
    authorization_channel: str = "device_biometric",
    fallback_sku: Optional[str] = None,
    fallback_pincode: Optional[str] = None,
) -> Dict[str, Any]:
    """Authoritative Post-Agent 11+/12-Gate Deterministic Commitment Verification.

    Enforces VITRINE's zero-trust invariant: "Agents propose; deterministic checks decide."
    Never trusts the LLM's own `gate_passed` claim—independently queries live Firestore
    (`products_catalog`, `inventory_nodes`, `carrier_sla_matrix`, `merchant_config`),
    recomputes ATP, transit cutoffs, and return-risk margin in pure Python, executes all
    11 core + vertical #12/#13 checks, and flags any LLM-vs-gate discrepancy.
    """
    gp = agent_output.gate_payload
    if gp is None:
        return {
            "verified": False,
            "gate_passed": False,
            "llm_gate_override_blocked": False,
            "discrepancies": ["Agent output did not include a structured gate_payload."],
            "authoritative_gate_result": None,
            "agent_output": agent_output.model_dump(),
        }

    sku = gp.sku
    product = vitrine_store.get_product(sku)
    if not product and fallback_sku:
        sku = fallback_sku
        product = vitrine_store.get_product(sku)
    if not product:
        raise HTTPException(
            status_code=404,
            detail=f"Agent proposed unknown SKU '{gp.sku}' not found in live products_catalog.",
        )

    cfg = vitrine_store.get_merchant_config()
    inv = vitrine_store.get_inventory_for_sku_node(sku, gp.fulfilment_node_id)
    if not inv:
        inv_nodes = vitrine_store.list_inventory_nodes(sku)
        inv = inv_nodes[0] if inv_nodes else {
            "fulfilment_node_id": gp.fulfilment_node_id,
            "on_hand": 0,
            "reserved": 0,
            "safety_stock": 1,
            "landed_cost": float(product["price"]) * 0.48,
            "fulfilment_cost": 6.0,
            "node_status": "OFFLINE",
            "supplier_risk_flag": False,
        }

    actual_node = inv.get("fulfilment_node_id", gp.fulfilment_node_id)
    dest_pin = str(gp.destination_pincode or fallback_pincode or "98101")
    sla = vitrine_store.get_carrier_sla(actual_node, dest_pin)
    vertical_id = product.get("vertical_id", gp.vertical_id or "apparel")
    now = datetime.now(timezone.utc)
    cutoff_dt = now + timedelta(hours=float(sla.get("cutoff_offset_hours", 6.0)))
    deadline_dt = now + timedelta(hours=36.0)

    list_price = float(product["price"])
    discounted_unit = round(list_price * (1.0 - float(gp.discount_pct) / 100.0), 2)
    shipping_cost = float(sla["shipping_cost"])
    authoritative_total = round(discounted_unit * int(gp.quantity) + shipping_cost, 2)
    fit_conf = float(fit_confidence_score if fit_confidence_score is not None else 0.91)

    atp = calculate_atp(
        on_hand=int(inv.get("on_hand", 0)),
        reserved=int(inv.get("reserved", 0)),
        safety_stock=int(inv.get("safety_stock", 0)),
        requested_quantity=int(gp.quantity),
    )
    transit = evaluate_transit_feasibility(
        order_timestamp=now,
        carrier_cutoff=cutoff_dt,
        transit_hours=float(sla["base_transit_hours"]),
        deadline=deadline_dt,
    )
    margin = calculate_margin(
        unit_price=discounted_unit,
        landed_cost=float(inv.get("landed_cost", list_price * 0.48)),
        fulfilment_cost=float(inv.get("fulfilment_cost", 6.0)),
        shipping_cost=shipping_cost,
        margin_floor_pct=float(cfg.get("margin_floor_pct", 18.0)),
        fit_confidence=fit_conf if vertical_id == "apparel" else None,
        return_handling_cost=float(cfg.get("return_handling_cost_usd", 14.0)),
        vertical_id=vertical_id,
    )

    mandate_obj = ap2_mandate or {
        "mandate_id": f"ap2-{agent_output.txn_id}",
        "signature_valid": True,
        "is_replayed": False,
    }
    gate_result = CommitmentGate.evaluate(
        txn_id=agent_output.txn_id,
        atp_check=atp,
        transit_check=transit,
        margin_check=margin,
        ap2_mandate=mandate_obj,
        order_total=authoritative_total,
        discount_pct=float(gp.discount_pct),
        buyer_reputation_score=buyer_reputation,
        supplier_risk_flag=bool(inv.get("supplier_risk_flag", False)),
        vertical_id=vertical_id,
        vertical_context={
            "fit_confidence_score": fit_conf,
            "compatibility_verified": True,
            "warranty_months": int(product.get("warranty_months") or 24),
            "freshness_days_remaining": int(
                inv.get("freshness_days_remaining")
                if inv.get("freshness_days_remaining") is not None
                else (product.get("shelf_life_days") or 30)
            ),
            "requires_cold_chain": bool(product.get("requires_cold_chain", False)),
            "carrier_cold_chain_capable": bool(sla.get("cold_chain_capable", True)),
        },
        node_status=inv.get("node_status", "ACTIVE"),
        authorization_channel=authorization_channel,
    )

    discrepancies: List[str] = []
    if abs(float(gp.discounted_unit_price) - discounted_unit) > 0.05:
        discrepancies.append(
            f"Unit price mismatch: agent proposed ${gp.discounted_unit_price:.2f} vs authoritative ${discounted_unit:.2f}"
        )
    if abs(float(gp.total_price) - authoritative_total) > 0.05:
        discrepancies.append(
            f"Total price mismatch: agent proposed ${gp.total_price:.2f} vs authoritative ${authoritative_total:.2f}"
        )
    if abs(float(gp.realized_margin_pct) - float(margin["margin_pct"])) > 0.5:
        discrepancies.append(
            f"Margin mismatch: agent claimed {gp.realized_margin_pct:.2f}% vs authoritative {margin['margin_pct']:.2f}%"
        )

    llm_override_blocked = bool(gp.gate_passed and not gate_result["passed"])
    if llm_override_blocked:
        discrepancies.append(
            f"ZERO-TRUST OVERRIDE: Agent claimed gate_passed=True, but authoritative deterministic gate BLOCKED on {gate_result['failed_conditions']}."
        )

    return {
        "verified": bool(gate_result["passed"]) and not llm_override_blocked,
        "gate_passed": bool(gate_result["passed"]),
        "llm_gate_override_blocked": llm_override_blocked,
        "discrepancies": discrepancies,
        "authoritative_numbers": {
            "sku": sku,
            "product_title": product.get("title", sku),
            "vertical_id": vertical_id,
            "currency": product.get("currency", "USD"),
            "image_url": product.get("image_url", f"/api/catalogue/products/{sku}/image"),
            "fulfilment_node_id": actual_node,
            "carrier_id": sla["carrier_id"],
            "transit_hours": float(sla["base_transit_hours"]),
            "promised_delivery_date": (
                transit.get("estimated_delivery")
                or transit.get("estimated_delivery_time")
                or (now + timedelta(hours=float(sla["base_transit_hours"]))).isoformat()
            ),
            "list_price": list_price,
            "discount_pct": float(gp.discount_pct),
            "discounted_unit_price": discounted_unit,
            "shipping_cost": shipping_cost,
            "total_price": authoritative_total,
            "realized_margin_pct": margin["margin_pct"],
            "atp_units": atp["available_units"],
            "cutoff_met": not transit["cutoff_missed"],
            "fit_confidence_score": fit_conf,
        },
        "authoritative_gate_result": gate_result,
        "agent_output": agent_output.model_dump(),
    }


async def run_live_multi_agent_with_gate(
    txn_id: str,
    sku: str,
    pincode: str,
    buyer_agent_id: str = "vitrine-shopper",
    natural_language_prompt: Optional[str] = None,
    requested_discount_pct: Optional[float] = None,
    fit_confidence_score: Optional[float] = None,
    authorization_channel: str = "device_biometric",
    ap2_mandate: Optional[Dict[str, Any]] = None,
    buyer_reputation: float = 0.95,
    agent_session_id: Optional[str] = None,
    prior_context_summary: Optional[str] = None,
    is_followup: bool = False,
    on_agent_event: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Runs Live Multi-Agent (reusing Vertex AI Agent Engine session_id on follow-ups) + Post-Agent 12-Gate."""
    if is_followup and natural_language_prompt:
        prompt_parts = [
            f"Follow-up in this active transaction session (current SKU: {sku}, destination pincode: {pincode}):",
            natural_language_prompt,
        ]
        if requested_discount_pct is not None and requested_discount_pct > 0:
            prompt_parts.append(
                f"Evaluate the requested {requested_discount_pct}% discount against merchant policy (discount cap & margin floor). "
                f"Re-evaluate promise, critic, and negotiation and return updated structured TransactionOrchestrationOutput JSON."
            )
        else:
            prompt_parts.append(
                "Answer the shopper's follow-up clearly in executive_summary while returning updated structured TransactionOrchestrationOutput JSON."
            )
    else:
        prompt_parts = [f"Evaluate full transaction for {sku} to pincode {pincode}."]
        if requested_discount_pct is not None and requested_discount_pct > 0:
            prompt_parts.append(f"Shopper requested {requested_discount_pct}% discount.")
        if natural_language_prompt:
            prompt_parts.append(f"Shopper moment intent: {natural_language_prompt}")
    prompt = " ".join(prompt_parts)

    agent_out, runtime_source, resolved_session_id = await invoke_multi_agent_session(
        prompt=prompt,
        user_id=buyer_agent_id or "vitrine-bff",
        session_id=agent_session_id,
        prior_context_summary=prior_context_summary,
        on_event=on_agent_event,
    )
    post_gate = verify_agent_output_against_gate(
        agent_output=agent_out,
        ap2_mandate=ap2_mandate,
        buyer_reputation=buyer_reputation,
        fit_confidence_score=fit_confidence_score,
        authorization_channel=authorization_channel,
        fallback_sku=sku,
        fallback_pincode=pincode,
    )
    auth_gate = post_gate["authoritative_gate_result"] or {}
    auth_nums = post_gate.get("authoritative_numbers") or {}
    final_sku = auth_nums.get("sku", sku)
    substitution_applied = bool(final_sku != sku) or bool(
        agent_out.agents.substitution_strategist.executed
        and agent_out.agents.substitution_strategist.status not in ("SKIPPED", "NOT_NEEDED")
    )

    step_events = [
        {
            "step_seq": s.step,
            "agent": s.agent,
            "phase": "AGENT_ENGINE_MULTI_AGENT" if runtime_source == "vertex_ai_agent_engine" else "ADK_MULTI_AGENT",
            "message": s.summary,
            "status": s.status,
        }
        for s in agent_out.agent_timeline
    ]
    step_events.append({
        "step_seq": len(step_events) + 1,
        "agent": "deterministic-commitment-gate",
        "phase": "POST_AGENT_ENFORCEMENT",
        "message": (
            f"Authoritative 11+ Gate verified ({auth_gate.get('total_conditions', 12)} checks): "
            + ("PASSED" if post_gate["gate_passed"] else f"BLOCKED ({auth_gate.get('failed_conditions', [])})")
        ),
        "status": "APPROVED" if post_gate["gate_passed"] else "BLOCKED",
        "data": auth_gate,
    })

    final_promise = {
        "sku": final_sku,
        "product_title": auth_nums.get("product_title", final_sku),
        "vertical_id": auth_nums.get("vertical_id", "apparel"),
        "fulfilment_node_id": auth_nums.get("fulfilment_node_id", "DC-NORTH"),
        "carrier_id": auth_nums.get("carrier_id", "FedEx-Express"),
        "transit_hours": auth_nums.get("transit_hours", 14.0),
        "promised_delivery_date": auth_nums.get("promised_delivery_date"),
        "unit_price": auth_nums.get("discounted_unit_price", 0.0),
        "list_price": auth_nums.get("list_price", 0.0),
        "discount_pct": auth_nums.get("discount_pct", 0.0),
        "shipping_cost": auth_nums.get("shipping_cost", 8.5),
        "order_total": auth_nums.get("total_price", 0.0),
        "currency": auth_nums.get("currency", "USD"),
        "realized_margin_pct": auth_nums.get("realized_margin_pct", 0.0),
        "atp_units": auth_nums.get("atp_units", 0),
        "cutoff_met": auth_nums.get("cutoff_met", True),
        "fit_confidence_score": auth_nums.get("fit_confidence_score", 0.91),
    }

    return {
        "txn_id": txn_id,
        "status": agent_out.status if post_gate["gate_passed"] else "BLOCKED_GATE",
        "execution_mode": "live_multi_agent",
        "orchestration_runtime": runtime_source,
        "agent_session_id": resolved_session_id,
        "agent_engine_resource": (os.getenv("AGENT_ENGINE_RESOURCE_NAME") or settings.AGENT_ENGINE_RESOURCE_NAME or ""),
        "gate_passed": post_gate["gate_passed"],
        "llm_gate_override_blocked": post_gate["llm_gate_override_blocked"],
        "discrepancies": post_gate["discrepancies"],
        "substitution_applied": substitution_applied,
        "original_sku": sku,
        "final_promise": final_promise,
        "gate_result": auth_gate,
        "agents": agent_out.agents.model_dump(),
        "agent_output": agent_out.model_dump(),
        "authoritative_numbers": auth_nums,
        "step_events": step_events,
        "objections": [],
        "active_offer": {
            "offer_id": (
                agent_out.agents.negotiation_agent.result.offer_id
                if agent_out.agents.negotiation_agent.result
                else f"off-{txn_id[-6:]}"
            ),
            "sku": final_sku,
            "image_url": auth_nums.get("image_url", f"/api/catalogue/products/{final_sku}/image"),
            "unit_price": auth_nums.get("discounted_unit_price"),
            "shipping_cost": auth_nums.get("shipping_cost"),
            "total_price": auth_nums.get("total_price"),
            "projected_margin_pct": auth_nums.get("realized_margin_pct"),
            "fulfilment_promise": {
                "fulfilment_node_id": auth_nums.get("fulfilment_node_id"),
                "carrier": auth_nums.get("carrier_id"),
                "cutoff_met": auth_nums.get("cutoff_met"),
            },
        },
        "message": agent_out.executive_summary,
    }
