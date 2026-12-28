"""The Configurable Multi-Vertical Commitment Gate (11 Core Invariants + 12+ Vertical Pack).

Design principle:
- Conditions 1–11 are universal commerce invariants evaluated deterministically.
- Conditions 12+ are pluggable vertical adapters loaded from Firestore (`gate_condition_profiles`):
    * apparel: COND_12_FIT_ASSURANCE (Virtual Try-On confidence & return-risk pricing)
    * electronics: COND_12_COMPATIBILITY_VERIFIED + COND_13_WARRANTY_AUTHENTICITY
    * grocery_qcommerce: COND_12_FRESHNESS_EXPIRY + COND_13_COLD_CHAIN_SLOT
- Strict Security Rule (§5.2): Voice/audio channels may NEVER authorize an AP2 mandate.
- Strict Numeric Integrity: Every calculation references a verifiable `computation_id`.
"""

from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from uuid import uuid4

from backend.app.gcp.store import vitrine_store


class CommitmentGate:
    """Configurable deterministic evaluator for commercial, fulfilment, and vertical conditions."""

    @staticmethod
    def evaluate(
        txn_id: str,
        atp_check: Dict[str, Any],
        transit_check: Dict[str, Any],
        margin_check: Dict[str, Any],
        ap2_mandate: Dict[str, Any],
        order_total: float,
        discount_pct: float,
        buyer_reputation_score: float,
        autonomy_max_order: Optional[float] = None,
        autonomy_discount_cap: Optional[float] = None,
        supplier_risk_flag: bool = False,
        vertical_id: str = "apparel",
        vertical_context: Optional[Dict[str, Any]] = None,
        node_status: str = "ACTIVE",
        regulatory_verified: bool = True,
        authorization_channel: str = "device_biometric",
    ) -> Dict[str, Any]:
        evaluation_id = f"gate-eval-{uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        vctx = vertical_context or {}

        # Read authoritative live merchant policy from Firestore (fast hot cache)
        cfg = vitrine_store.get_merchant_config()
        max_order = float(autonomy_max_order if autonomy_max_order is not None else cfg.get("max_order_usd", 250.0))
        discount_cap = float(autonomy_discount_cap if autonomy_discount_cap is not None else cfg.get("max_discount_pct", 15.0))
        rep_floor = float(cfg.get("buyer_reputation_floor", 0.40))
        min_fit = float(cfg.get("min_fit_confidence", 0.65))
        kill_switch = bool(cfg.get("kill_switch_active", False))

        # ------------------------------------------------------------------
        # CORE CONDITIONS 1–11 (Universal Commerce Invariants)
        # ------------------------------------------------------------------

        # 1. Carrier Cutoff
        cond_01 = {
            "condition_id": "COND_01_CARRIER_CUTOFF",
            "name": "Carrier Cutoff Adherence",
            "category": "core",
            "passed": not transit_check.get("cutoff_missed", False),
            "observed_value": transit_check.get("cutoff_delta_hours", 0.0),
            "threshold_value": 0.0,
            "evidence_ref": transit_check.get("computation_id", "transit_calculator"),
        }

        # 2. ATP Safety Stock
        cond_02 = {
            "condition_id": "COND_02_ATP_SAFETY_STOCK",
            "name": "ATP Inventory Safety Preserved",
            "category": "core",
            "passed": bool(atp_check.get("is_satisfiable", False)),
            "observed_value": atp_check.get("available_units", 0),
            "threshold_value": atp_check.get("requested_quantity", 1),
            "evidence_ref": atp_check.get("computation_id", "atp_calculator"),
        }

        # 3. Transit Feasibility
        cond_03 = {
            "condition_id": "COND_03_TRANSIT_FEASIBILITY",
            "name": "Transit Distance & Time Feasibility",
            "category": "core",
            "passed": bool(transit_check.get("is_feasible", False)),
            "observed_value": transit_check.get("transit_hours", 0.0),
            "threshold_value": 48.0,
            "evidence_ref": transit_check.get("computation_id", "maps_matrix"),
        }

        # 4. AP2 Mandate Valid & Non-Audio Device-Bound Authorization (§5.2)
        channel_is_audio = (authorization_channel or "").lower() in ("voice", "audio", "speech")
        mandate_valid = (
            bool(ap2_mandate.get("signature_valid", True))
            and not bool(ap2_mandate.get("is_replayed", False))
            and not channel_is_audio
        )
        observed_mandate_status = (
            "REJECTED_AUDIO_CHANNEL"
            if channel_is_audio
            else ("VALID_DEVICE_SIGNED" if mandate_valid else "INVALID_OR_REPLAYED")
        )
        cond_04 = {
            "condition_id": "COND_04_AP2_MANDATE_VALID",
            "name": "AP2 Payment Mandate & Device Credential Verified",
            "category": "core",
            "passed": mandate_valid,
            "observed_value": observed_mandate_status,
            "threshold_value": "VALID_DEVICE_SIGNED",
            "evidence_ref": ap2_mandate.get("checkout_hash") or ap2_mandate.get("mandate_id", "none"),
        }

        # 5. Margin Floor (includes dynamic Fit-Assurance return-risk floor for apparel)
        cond_05 = {
            "condition_id": "COND_05_MARGIN_FLOOR",
            "name": "Realized Margin Above Policy Floor",
            "category": "core",
            "passed": not bool(margin_check.get("violates_floor", False)),
            "observed_value": margin_check.get("margin_pct", 0.0),
            "threshold_value": margin_check.get("margin_floor_pct", 18.0),
            "evidence_ref": margin_check.get("computation_id", "margin_calculator"),
        }

        # 6. Discount Cap
        cond_06 = {
            "condition_id": "COND_06_DISCOUNT_CAP",
            "name": "Discount Within Autonomous Cap",
            "category": "core",
            "passed": float(discount_pct) <= discount_cap,
            "observed_value": round(float(discount_pct), 2),
            "threshold_value": discount_cap,
            "evidence_ref": "firestore:merchant_config",
        }

        # 7. Order Value Limit (also fails if Kill Switch is active)
        cond_07 = {
            "condition_id": "COND_07_ORDER_VALUE_LIMIT",
            "name": "Order Value Within Autonomy Limit & Kill Switch Clear",
            "category": "core",
            "passed": (float(order_total) <= max_order) and (not kill_switch),
            "observed_value": "KILL_SWITCH_ACTIVE" if kill_switch else round(float(order_total), 2),
            "threshold_value": max_order,
            "evidence_ref": "firestore:merchant_config",
        }

        # 8. Buyer Reputation
        cond_08 = {
            "condition_id": "COND_08_BUYER_REPUTATION",
            "name": "Buyer Agent Reputation Tier",
            "category": "core",
            "passed": float(buyer_reputation_score) >= rep_floor,
            "observed_value": round(float(buyer_reputation_score), 2),
            "threshold_value": rep_floor,
            "evidence_ref": "trust_screener",
        }

        # 9. Node Operational Status
        cond_09 = {
            "condition_id": "COND_09_NODE_OPERATIONAL",
            "name": "Fulfilment Node Active and Operational",
            "category": "core",
            "passed": (node_status or "ACTIVE").upper() == "ACTIVE",
            "observed_value": (node_status or "ACTIVE").upper(),
            "threshold_value": "ACTIVE",
            "evidence_ref": "firestore:inventory_nodes",
        }

        # 10. Supplier Risk Sentinel Clear
        cond_10 = {
            "condition_id": "COND_10_SUPPLIER_RISK_CLEAR",
            "name": "Supplier Disruption Circuit Breaker Clear",
            "category": "core",
            "passed": not bool(supplier_risk_flag),
            "observed_value": "DISRUPTED" if supplier_risk_flag else "CLEAR",
            "threshold_value": "CLEAR",
            "evidence_ref": "sent_supplier_risk",
        }

        # 11. Regulatory Attribute Verification
        cond_11 = {
            "condition_id": "COND_11_PRODUCT_REGULATORY_CLEAR",
            "name": "Product Claims Verified & Regulated Attributes Locked",
            "category": "core",
            "passed": bool(regulatory_verified),
            "observed_value": "VERIFIED" if regulatory_verified else "UNVERIFIED",
            "threshold_value": "VERIFIED",
            "evidence_ref": "catalog_provenance",
        }

        conditions: List[Dict[str, Any]] = [
            cond_01, cond_02, cond_03, cond_04, cond_05, cond_06,
            cond_07, cond_08, cond_09, cond_10, cond_11,
        ]

        # ------------------------------------------------------------------
        # PLUGGABLE VERTICAL CONDITIONS (12+) — Loaded from Firestore Profiles
        # ------------------------------------------------------------------
        profile = vitrine_store.get_gate_profile(vertical_id)
        for vc in profile.get("vertical_conditions", []):
            if not vc.get("enabled", True):
                continue
            cid = vc["condition_id"]
            threshold = vc.get("threshold")

            if cid == "COND_12_FIT_ASSURANCE":
                fit_score = float(vctx.get("fit_confidence_score", 0.91))
                eff_threshold = float(min_fit if threshold is None else max(min_fit, float(threshold)))
                conditions.append({
                    "condition_id": cid,
                    "name": vc.get("name", "Fit Assurance & Return-Risk Threshold"),
                    "category": f"vertical:{vertical_id}",
                    "passed": fit_score >= eff_threshold,
                    "observed_value": round(fit_score, 2),
                    "threshold_value": round(eff_threshold, 2),
                    "evidence_ref": vctx.get("fit_evidence_ref", "vto_fit_assurance"),
                    "ucp_extension": vc.get("ucp_extension", "com.cognizant.vitrine.fit_assurance"),
                })

            elif cid == "COND_12_COMPATIBILITY_VERIFIED":
                compat = bool(vctx.get("compatibility_verified", True))
                conditions.append({
                    "condition_id": cid,
                    "name": vc.get("name", "Hardware / Spec Compatibility Verified"),
                    "category": f"vertical:{vertical_id}",
                    "passed": compat,
                    "observed_value": "COMPATIBLE" if compat else "MISMATCH_OR_UNVERIFIED",
                    "threshold_value": "COMPATIBLE",
                    "evidence_ref": "spec_sheet_provenance",
                    "ucp_extension": vc.get("ucp_extension", "com.cognizant.vitrine.compatibility_check"),
                })

            elif cid == "COND_13_WARRANTY_AUTHENTICITY":
                warranty_mo = int(vctx.get("warranty_months", 24))
                min_mo = int(threshold or 12)
                conditions.append({
                    "condition_id": cid,
                    "name": vc.get("name", "Authorized Warranty & Provenance Lock"),
                    "category": f"vertical:{vertical_id}",
                    "passed": warranty_mo >= min_mo,
                    "observed_value": f"{warranty_mo}m",
                    "threshold_value": f"{min_mo}m",
                    "evidence_ref": "authorized_oem_registry",
                    "ucp_extension": vc.get("ucp_extension", "com.cognizant.vitrine.authenticity_lock"),
                })

            elif cid == "COND_12_FRESHNESS_EXPIRY":
                days_rem = int(vctx.get("freshness_days_remaining", 14))
                min_days = int(threshold or 7)
                conditions.append({
                    "condition_id": cid,
                    "name": vc.get("name", "Minimum Freshness Shelf-Life Preserved"),
                    "category": f"vertical:{vertical_id}",
                    "passed": days_rem >= min_days,
                    "observed_value": f"{days_rem}d",
                    "threshold_value": f"{min_days}d",
                    "evidence_ref": "firestore:inventory_nodes",
                    "ucp_extension": vc.get("ucp_extension", "com.cognizant.vitrine.freshness_guarantee"),
                })

            elif cid == "COND_13_COLD_CHAIN_SLOT":
                req_cold = bool(vctx.get("requires_cold_chain", False))
                carrier_cold = bool(vctx.get("carrier_cold_chain_capable", True))
                cold_ok = (not req_cold) or carrier_cold
                conditions.append({
                    "condition_id": cid,
                    "name": vc.get("name", "Cold-Chain Carrier & 2-Hr Slot Verified"),
                    "category": f"vertical:{vertical_id}",
                    "passed": cold_ok,
                    "observed_value": "COLD_CHAIN_OK" if cold_ok else "COLD_CHAIN_MISSING",
                    "threshold_value": "COLD_CHAIN_OK",
                    "evidence_ref": "firestore:carrier_sla_matrix",
                    "ucp_extension": vc.get("ucp_extension", "com.cognizant.vitrine.cold_chain_sla"),
                })

        all_passed = all(c["passed"] for c in conditions)
        failed_ids = [c["condition_id"] for c in conditions if not c["passed"]]

        # Requires human approval if commercial caps breached (margin/discount/value) while operational/security passed
        requires_human = (
            (not all_passed)
            and (not cond_05["passed"] or not cond_06["passed"] or not cond_07["passed"])
            and (cond_01["passed"] and cond_02["passed"] and cond_03["passed"] and cond_04["passed"])
            and (not kill_switch)
        )

        return {
            "evaluation_id": evaluation_id,
            "txn_id": txn_id,
            "vertical_id": vertical_id,
            "vertical_display_name": profile.get("display_name", vertical_id.title()),
            "total_conditions": len(conditions),
            "passed_count": sum(1 for c in conditions if c["passed"]),
            "passed": all_passed,
            "failed_conditions": failed_ids,
            "requires_human_approval": requires_human,
            "kill_switch_active": kill_switch,
            "conditions": conditions,
            "evaluated_at": now_iso,
        }
