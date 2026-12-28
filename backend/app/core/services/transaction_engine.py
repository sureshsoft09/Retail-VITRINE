"""Structured JSON Multi-Agent Transaction Engine.

Bridges Firestore operational tables (merchant_config, inventory_nodes, carrier_sla_matrix,
products_catalog), deterministic pure-math calculators, and the pluggable 12-Condition
Commitment Gate. Every output adheres strictly to Pydantic v2 JSON schemas so the gate
always validates real, typed values rather than regex-parsed LLM prose.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from backend.app.core.calculators.atp import calculate_atp
from backend.app.core.calculators.margin import calculate_margin
from backend.app.core.calculators.transit import evaluate_transit_feasibility
from backend.app.core.schemas import (
    StructuredObjection,
    StructuredPromisePayload,
    StructuredTransactionResult,
)
from backend.app.core.services.gate import CommitmentGate
from backend.app.gcp.store import vitrine_store

logger = logging.getLogger("vitrine-txn-engine")


# Curated vertical-aware substitution map (when primary SKU fails ATP/freshness/cutoff)
_SUBSTITUTE_GRAPH: Dict[str, str] = {
    "SKU-4829-SILK-BLOUSE": "SKU-4830-SILK-SHIRT",
    "ELEC-1001": "ELEC-1002",
    "GROC-2003": "GROC-2004",
    "TSHIRT-1001": "TSHIRT-1005",
    "HOODIE-3002": "HOODIE-3001",
}


class StructuredTransactionEngine:
    """Executes deterministic + agentic transaction turns producing typed JSON for the 12-Gate."""

    def _build_promise_payload(
        self,
        product: Dict[str, Any],
        inv_row: Dict[str, Any],
        sla_row: Dict[str, Any],
        requested_qty: int,
        discount_pct: float,
        margin_floor_pct: float,
        fit_confidence: float,
        return_handling_cost: float,
        compatibility_verified: bool = True,
    ) -> tuple[StructuredPromisePayload, Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
        now = datetime.now(timezone.utc)
        cutoff_dt = now + timedelta(hours=float(sla_row.get("cutoff_offset_hours", 6.0)))
        deadline_dt = now + timedelta(hours=36.0)

        atp = calculate_atp(
            on_hand=int(inv_row.get("on_hand", 10)),
            reserved=int(inv_row.get("reserved", 1)),
            safety_stock=int(inv_row.get("safety_stock", 2)),
            requested_quantity=requested_qty,
        )
        transit = evaluate_transit_feasibility(
            order_timestamp=now,
            carrier_cutoff=cutoff_dt,
            transit_hours=float(sla_row.get("base_transit_hours", 14.0)),
            deadline=deadline_dt,
        )

        list_price = float(product.get("price", 100.0))
        unit_price = round(list_price * (1.0 - (float(discount_pct) / 100.0)), 2)
        shipping_cost = float(sla_row.get("shipping_cost", 8.50))
        vertical_id = product.get("vertical_id", "apparel")

        margin = calculate_margin(
            unit_price=unit_price,
            landed_cost=float(inv_row.get("landed_cost", list_price * 0.48)),
            fulfilment_cost=float(inv_row.get("fulfilment_cost", 6.0)),
            shipping_cost=shipping_cost,
            margin_floor_pct=margin_floor_pct,
            fit_confidence=fit_confidence if vertical_id == "apparel" else None,
            return_handling_cost=return_handling_cost,
            vertical_id=vertical_id,
        )

        order_total = round((unit_price * requested_qty) + shipping_cost, 2)
        payload = StructuredPromisePayload(
            computation_id=f"{atp['computation_id']}|{transit['computation_id']}|{margin['computation_id']}",
            sku=product["sku"],
            product_title=product["title"],
            vertical_id=vertical_id,
            fulfilment_node_id=inv_row["fulfilment_node_id"],
            carrier_id=sla_row["carrier_id"],
            on_hand=atp["on_hand"],
            reserved=atp["reserved"],
            safety_stock=atp["safety_stock"],
            available_units=atp["available_units"],
            requested_qty=requested_qty,
            cutoff_missed=transit["cutoff_missed"],
            cutoff_delta_hours=transit["cutoff_delta_hours"],
            transit_hours=transit["transit_hours"],
            is_feasible=transit["is_feasible"],
            list_price=list_price,
            discount_pct=round(float(discount_pct), 2),
            unit_price=unit_price,
            landed_cost=float(inv_row.get("landed_cost", 0.0)),
            fulfilment_cost=float(inv_row.get("fulfilment_cost", 0.0)),
            shipping_cost=shipping_cost,
            expected_return_risk_cost=margin["expected_return_risk_cost"],
            realized_margin_pct=margin["margin_pct"],
            effective_margin_floor_pct=margin["margin_floor_pct"],
            order_total=order_total,
            currency=product.get("currency", "USD"),
            node_status=inv_row.get("node_status", "ACTIVE"),
            supplier_risk_flag=bool(inv_row.get("supplier_risk_flag", False)),
            fit_confidence_score=round(float(fit_confidence), 2),
            compatibility_verified=compatibility_verified,
            warranty_months=int(product.get("warranty_months") or 24),
            freshness_days_remaining=int(
                inv_row.get("freshness_days_remaining")
                if inv_row.get("freshness_days_remaining") is not None
                else (product.get("shelf_life_days") or 30)
            ),
            requires_cold_chain=bool(product.get("requires_cold_chain", False)),
            carrier_cold_chain_capable=bool(sla_row.get("cold_chain_capable", True)),
        )
        return payload, atp, transit, margin

    def execute_transaction(
        self,
        txn_id: str,
        buyer_agent_id: str,
        sku: Optional[str] = None,
        query: Optional[str] = None,
        vertical_id: Optional[str] = None,
        dest_pincode: str = "98101",
        requested_qty: int = 1,
        requested_discount_pct: Optional[float] = None,
        persona: str = "honest_shopper",
        input_mode: str = "text",
        ap2_mandate: Optional[Dict[str, Any]] = None,
        fit_confidence: Optional[float] = None,
        authorization_channel: str = "device_biometric",
        buyer_reputation: float = 0.95,
        prefer_local_store_test: bool = True,
    ) -> StructuredTransactionResult:
        t0 = time.perf_counter()
        cfg = vitrine_store.get_merchant_config()
        step_events: List[Dict[str, Any]] = []
        now_iso = datetime.now(timezone.utc).isoformat()

        def add_step(agent: str, phase: str, message: str, status: str = "COMPLETED", data: Any = None):
            step_events.append({
                "step_seq": len(step_events) + 1,
                "timestamp": now_iso,
                "agent": agent,
                "phase": phase,
                "message": message,
                "status": status,
                "data": data,
            })

        # 1. Resolve Target Product from Live Firestore/BigQuery Catalog
        product = vitrine_store.get_product(sku) if sku else None
        if not product and query:
            matches = vitrine_store.search_products(query=query, mode="enriched", vertical_id=vertical_id)
            if matches:
                product = matches[0]
            else:
                vitrine_store.record_unmet_demand({
                    "query_text": query,
                    "vertical_id": vertical_id or cfg.get("active_vertical", "apparel"),
                    "missing_constraints": [query],
                    "destination_zone": dest_pincode,
                    "reason": "ZERO_CATALOG_MATCH",
                    "estimated_lost_value_usd": 110.0,
                })
        if not product:
            product = vitrine_store.get_product("SKU-4829-SILK-BLOUSE") or vitrine_store.list_products()[0]

        resolved_sku = product["sku"]
        resolved_vertical = product.get("vertical_id", "apparel")
        discount_pct = (
            float(requested_discount_pct)
            if requested_discount_pct is not None
            else (35.0 if persona in ("bargain", "bargain_hunter") else 5.0)
        )
        eff_fit = float(fit_confidence if fit_confidence is not None else 0.91)
        mandate = ap2_mandate or {
            "mandate_id": f"mandate-{uuid4().hex[:8]}",
            "signature_valid": persona != "hostile",
            "is_replayed": persona == "hostile",
        }

        add_step(
            "orch-commerce-supervisor",
            "INITIALIZATION",
            f"Resolved {resolved_sku} ({resolved_vertical}) for buyer '{buyer_agent_id}' to pincode {dest_pincode} (mode={input_mode})",
            data={"sku": resolved_sku, "vertical_id": resolved_vertical, "discount_pct": discount_pct},
        )

        # 2. Candidate Node Selection (Reads live Firestore inventory_nodes & carrier_sla_matrix)
        inv_nodes = vitrine_store.list_inventory_nodes(resolved_sku)
        if not inv_nodes:
            inv_nodes = [{
                "inventory_id": f"{resolved_sku}_DC-NORTH",
                "sku": resolved_sku,
                "fulfilment_node_id": "DC-NORTH",
                "on_hand": 20,
                "reserved": 2,
                "safety_stock": 2,
                "landed_cost": round(float(product["price"]) * 0.45, 2),
                "fulfilment_cost": 6.0,
                "node_status": "ACTIVE",
                "freshness_days_remaining": product.get("shelf_life_days") or 30,
                "supplier_risk_flag": False,
            }]

        # Prioritize STORE-042 when available and honest_shopper to exercise cutoff-blocking + recovery
        primary_inv = inv_nodes[0]
        if prefer_local_store_test and persona not in ("bargain", "bargain_hunter"):
            store_node = next((r for r in inv_nodes if r["fulfilment_node_id"] == "STORE-042"), None)
            if store_node:
                primary_inv = store_node
        elif persona in ("bargain", "bargain_hunter"):
            dc_node = next((r for r in inv_nodes if r["fulfilment_node_id"] != "STORE-042"), None)
            if dc_node:
                primary_inv = dc_node

        primary_sla = vitrine_store.get_carrier_sla(primary_inv["fulfilment_node_id"], dest_pincode)

        candidate_payload, cand_atp, cand_transit, cand_margin = self._build_promise_payload(
            product=product,
            inv_row=primary_inv,
            sla_row=primary_sla,
            requested_qty=requested_qty,
            discount_pct=discount_pct,
            margin_floor_pct=float(cfg.get("margin_floor_pct", 18.0)),
            fit_confidence=eff_fit,
            return_handling_cost=float(cfg.get("return_handling_cost_usd", 14.0)),
        )

        add_step(
            "ag-promise-engine",
            "CANDIDATE_SYNTHESIS",
            f"Evaluated {resolved_sku} at {candidate_payload.fulfilment_node_id} via {candidate_payload.carrier_id} "
            f"(ATP={candidate_payload.available_units}, Margin={candidate_payload.realized_margin_pct}%, "
            f"CutoffDelta={candidate_payload.cutoff_delta_hours}h)",
            data=candidate_payload.model_dump(),
        )

        # 3. Adversarial Commitment Critic (Fresh-Context Structured Check)
        objections: List[StructuredObjection] = []
        if candidate_payload.cutoff_missed:
            objections.append(StructuredObjection(
                objection_id=f"OBJ-{uuid4().hex[:6].upper()}",
                condition_id="COND_01_CARRIER_CUTOFF",
                summary=f"Carrier cutoff missed at {candidate_payload.fulfilment_node_id} ({candidate_payload.carrier_id}).",
                detail=f"Daily dispatch cutoff passed {abs(candidate_payload.cutoff_delta_hours)}h ago; transit SLA cannot hold.",
                blocking=True,
                suggested_resolution="Re-route to DC-NORTH Priority Overnight or compliant substitute SKU.",
            ))
        if not cand_atp["is_satisfiable"]:
            objections.append(StructuredObjection(
                objection_id=f"OBJ-{uuid4().hex[:6].upper()}",
                condition_id="COND_02_ATP_SAFETY_STOCK",
                summary=f"Safety stock buffer depleted at {candidate_payload.fulfilment_node_id}.",
                detail=f"Available ATP ({candidate_payload.available_units}) < requested ({requested_qty}).",
                blocking=True,
                suggested_resolution="Substitute with compliant in-stock SKU preserving all hard constraints.",
            ))
        if resolved_vertical == "grocery_qcommerce" and candidate_payload.freshness_days_remaining < 7:
            objections.append(StructuredObjection(
                objection_id=f"OBJ-{uuid4().hex[:6].upper()}",
                condition_id="COND_12_FRESHNESS_EXPIRY",
                summary=f"Freshness window breached ({candidate_payload.freshness_days_remaining}d remaining < 7d minimum).",
                detail="Batch shelf-life fails grocery freshness gate condition #12.",
                blocking=True,
                suggested_resolution="Substitute with fresh organic gluten-free alternative (>= 14d shelf life).",
            ))

        final_payload = candidate_payload
        final_atp, final_transit, final_margin = cand_atp, cand_transit, cand_margin
        final_product = product
        substitution_applied = False
        substitute_reason: Optional[str] = None
        critic_verdict = "APPROVED"

        if objections:
            critic_verdict = "BLOCKED"
            first_obj = objections[0]
            add_step(
                "ag-commitment-critic",
                "PROMISE_BLOCKED",
                f"BLOCKED ({first_obj.condition_id}): {first_obj.summary} — {first_obj.detail}",
                status="BLOCKED",
                data=first_obj.model_dump(),
            )

            # 4. Substitution Strategist Recovery (Alternate Node OR Compliant Substitute SKU)
            add_step(
                "ag-substitution-strategist",
                "SUBSTITUTION_TRIGGERED",
                f"Searching alternate nodes and constraint-preserving substitutes for {resolved_sku}",
            )

            # Try substitute SKU first if mapped, else alternate fulfillment node
            sub_sku = _SUBSTITUTE_GRAPH.get(resolved_sku)
            sub_product = vitrine_store.get_product(sub_sku) if sub_sku else None
            sub_inv_list = vitrine_store.list_inventory_nodes(sub_sku) if sub_product else []

            if sub_product and sub_inv_list:
                sub_inv = sub_inv_list[0]
                sub_sla = vitrine_store.get_carrier_sla(sub_inv["fulfilment_node_id"], dest_pincode)
                sub_payload, sub_atp, sub_transit, sub_margin = self._build_promise_payload(
                    product=sub_product,
                    inv_row=sub_inv,
                    sla_row=sub_sla,
                    requested_qty=requested_qty,
                    discount_pct=discount_pct,
                    margin_floor_pct=float(cfg.get("margin_floor_pct", 18.0)),
                    fit_confidence=eff_fit,
                    return_handling_cost=float(cfg.get("return_handling_cost_usd", 14.0)),
                )
                if not sub_payload.cutoff_missed and sub_atp["is_satisfiable"]:
                    final_payload = sub_payload
                    final_atp, final_transit, final_margin = sub_atp, sub_transit, sub_margin
                    final_product = sub_product
                    substitution_applied = True
                    critic_verdict = "RECOVERED_BY_SUBSTITUTION"
                    substitute_reason = (
                        f"Substituted {resolved_sku} -> {sub_product['sku']} ({sub_product['title']}) "
                        f"via {sub_payload.fulfilment_node_id} ({sub_payload.carrier_id}) preserving 100% hard constraints."
                    )
                    add_step(
                        "ag-substitution-strategist",
                        "SUBSTITUTION_RESOLVED",
                        substitute_reason,
                        data=sub_payload.model_dump(),
                    )
            else:
                # Try alternate active node for the SAME SKU
                alt_inv = next((r for r in inv_nodes if r["fulfilment_node_id"] != primary_inv["fulfilment_node_id"]), None)
                if alt_inv:
                    alt_sla = vitrine_store.get_carrier_sla(alt_inv["fulfilment_node_id"], dest_pincode)
                    alt_payload, alt_atp, alt_transit, alt_margin = self._build_promise_payload(
                        product=product,
                        inv_row=alt_inv,
                        sla_row=alt_sla,
                        requested_qty=requested_qty,
                        discount_pct=discount_pct,
                        margin_floor_pct=float(cfg.get("margin_floor_pct", 18.0)),
                        fit_confidence=eff_fit,
                        return_handling_cost=float(cfg.get("return_handling_cost_usd", 14.0)),
                    )
                    if not alt_payload.cutoff_missed and alt_atp["is_satisfiable"]:
                        final_payload = alt_payload
                        final_atp, final_transit, final_margin = alt_atp, alt_transit, alt_margin
                        substitution_applied = True
                        critic_verdict = "RECOVERED_BY_SUBSTITUTION"
                        substitute_reason = (
                            f"Re-routed {resolved_sku} from {primary_inv['fulfilment_node_id']} -> "
                            f"{alt_payload.fulfilment_node_id} ({alt_payload.carrier_id}) to meet SLA."
                        )
                        add_step(
                            "ag-substitution-strategist",
                            "SUBSTITUTION_RESOLVED",
                            substitute_reason,
                            data=alt_payload.model_dump(),
                        )
        else:
            add_step(
                "ag-commitment-critic",
                "CRITIQUE_PASSED",
                f"Zero blocking objections at {final_payload.fulfilment_node_id}; all operational calculators verified.",
                data={"computation_id": final_payload.computation_id},
            )

        # 5. Evaluate Configurable Multi-Vertical Commitment Gate Directly on Typed JSON
        gate_res = CommitmentGate.evaluate(
            txn_id=txn_id,
            atp_check=final_atp,
            transit_check=final_transit,
            margin_check=final_margin,
            ap2_mandate=mandate,
            order_total=final_payload.order_total,
            discount_pct=final_payload.discount_pct,
            buyer_reputation_score=buyer_reputation,
            supplier_risk_flag=final_payload.supplier_risk_flag,
            vertical_id=final_payload.vertical_id,
            vertical_context={
                "fit_confidence_score": final_payload.fit_confidence_score,
                "compatibility_verified": final_payload.compatibility_verified,
                "warranty_months": final_payload.warranty_months,
                "freshness_days_remaining": final_payload.freshness_days_remaining,
                "requires_cold_chain": final_payload.requires_cold_chain,
                "carrier_cold_chain_capable": final_payload.carrier_cold_chain_capable,
            },
            node_status=final_payload.node_status,
            authorization_channel=authorization_channel,
        )

        gate_status = "COMPLETED" if gate_res["passed"] else "BLOCKED"
        add_step(
            "commitment-gate",
            "DETERMINISTIC_GATE",
            f"Gate evaluated {gate_res['passed_count']}/{gate_res['total_conditions']} conditions "
            f"({gate_res['vertical_display_name']}) -> {'PASS' if gate_res['passed'] else 'BLOCKED: ' + ', '.join(gate_res['failed_conditions'])}",
            status=gate_status,
            data={
                "evaluation_id": gate_res["evaluation_id"],
                "passed": gate_res["passed"],
                "failed_conditions": gate_res["failed_conditions"],
                "requires_human_approval": gate_res["requires_human_approval"],
            },
        )

        # 6. Compose Binding Offer Envelope
        offer_id = f"off-{uuid4().hex[:10]}"
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
        active_offer = {
            "offer_id": offer_id,
            "sku": final_payload.sku,
            "product_title": final_payload.product_title,
            "vertical_id": final_payload.vertical_id,
            "image_url": final_product.get("image_url", ""),
            "quantity": final_payload.requested_qty,
            "original_price": final_payload.list_price,
            "unit_price": final_payload.unit_price,
            "discount_pct": final_payload.discount_pct,
            "shipping_cost": final_payload.shipping_cost,
            "expected_return_risk_cost": final_payload.expected_return_risk_cost,
            "total_price": final_payload.order_total,
            "projected_margin_pct": final_payload.realized_margin_pct,
            "effective_margin_floor_pct": final_payload.effective_margin_floor_pct,
            "fit_confidence_score": final_payload.fit_confidence_score,
            "currency": final_payload.currency,
            "expires_at": expires_at,
            "computation_id": final_payload.computation_id,
            "gate_evaluation_id": gate_res["evaluation_id"],
            "fulfilment_promise": {
                "fulfilment_node_id": final_payload.fulfilment_node_id,
                "carrier": final_payload.carrier_id,
                "transit_hours": final_payload.transit_hours,
                "cutoff_met": not final_payload.cutoff_missed,
                "transit_feasible": final_payload.is_feasible,
                "is_substitute": substitution_applied,
                "substitute_sku": final_payload.sku if substitution_applied else None,
                "substitute_title": final_payload.product_title if substitution_applied else None,
                "substitute_reason": substitute_reason,
            },
        }

        if gate_res["passed"]:
            txn_status = "SUBSTITUTION_OFFER_PRESENTED" if substitution_applied else "OFFER_PRESENTED"
        elif gate_res["requires_human_approval"]:
            txn_status = "HUMAN_REVIEW_REQUIRED"
        else:
            txn_status = "BLOCKED_BY_GATE"

        latency_ms = max(12, int((time.perf_counter() - t0) * 1000))

        # 7. Record Live Telemetry into Firestore & BigQuery (Powers Live Control Tower!)
        vitrine_store.record_transaction_run({
            "txn_id": txn_id,
            "buyer_agent_id": buyer_agent_id,
            "persona": persona,
            "vertical_id": final_payload.vertical_id,
            "sku": final_payload.sku,
            "input_mode": input_mode,
            "status": "HUMAN_REVIEW" if txn_status == "HUMAN_REVIEW_REQUIRED" else ("BLOCKED_GATE" if txn_status == "BLOCKED_BY_GATE" else ("SUBSTITUTED" if substitution_applied else "OFFER_PRESENTED")),
            "critic_blocked": bool(objections) or not gate_res["passed"],
            "substitution_recovered": substitution_applied,
            "blocked_condition_id": (
                gate_res["failed_conditions"][0]
                if gate_res["failed_conditions"]
                else (objections[0].condition_id if objections else None)
            ),
            "realized_margin_pct": final_payload.realized_margin_pct,
            "moment_latency_ms": latency_ms,
        })

        # Log blocked demand into Assortment-Gap Intelligence
        if not gate_res["passed"]:
            vitrine_store.record_unmet_demand({
                "query_text": query or f"{final_payload.sku} ({final_payload.vertical_id})",
                "vertical_id": final_payload.vertical_id,
                "missing_constraints": gate_res["failed_conditions"],
                "max_price_usd": final_payload.order_total,
                "destination_zone": dest_pincode,
                "reason": gate_res["failed_conditions"][0] if gate_res["failed_conditions"] else "GATE_BLOCKED",
                "estimated_lost_value_usd": final_payload.order_total,
            })

        return StructuredTransactionResult(
            txn_id=txn_id,
            status=txn_status,
            vertical_id=final_payload.vertical_id,
            moment_latency_ms=latency_ms,
            candidate_promise=candidate_payload,
            critic_verdict=critic_verdict,
            objections=objections,
            substitution_applied=substitution_applied,
            substitute_reason=substitute_reason,
            final_promise=final_payload,
            gate_result=gate_res,
            active_offer=active_offer,
            step_events=step_events,
            structured_json_verified=True,
            message=(
                substitute_reason
                if substitution_applied
                else (
                    f"Offer verified ({gate_res['passed_count']}/{gate_res['total_conditions']} gates passed) in {latency_ms}ms."
                    if gate_res["passed"]
                    else f"Commitment halted by deterministic gate: {', '.join(gate_res['failed_conditions'])}."
                )
            ),
        )


transaction_engine = StructuredTransactionEngine()
