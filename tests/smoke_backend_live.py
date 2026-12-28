"""Layer 3 Live Backend Smoke Test (`vitrine-ucp :8082` + `vitrine-bff :8080` + Live ADK Post-Agent Gate).

Tests live against `commerceagentathonproj` (Firestore + BigQuery):
  1. vitrine-ucp (:8082): /.well-known/ucp (4 transports, 9 capabilities), /.well-known/agent-card.json
  2. vitrine-bff (:8080): Live Control Tower DB metrics, Raw vs Enriched catalog search, Multi-vertical transactions
  3. Post-Agent Deterministic 11+ Gate Enforcement (/api/gate/validate-agent-output):
     - Honest agent JSON -> verified=True, gate_passed=True
     - Hallucinating agent claiming gate_passed=True on 40% discount -> llm_gate_override_blocked=True, gate_passed=False
  4. Full Live BFF -> ADK Web (:8000) -> Post-Agent 12-Gate Enforcement (execution_mode='live_adk_agent')
  5. BigQuery SHA-256 Ledger Integrity Verification (/api/admin/ledger/verify)
"""

from __future__ import annotations

import json
import sys
import time
import httpx

UCP_BASE = "http://127.0.0.1:8082"
BFF_BASE = "http://127.0.0.1:8080"


def wait_ready(client: httpx.Client, url: str, name: str) -> dict:
    last_err = None
    for _ in range(30):
        try:
            r = client.get(url)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            last_err = exc
        time.sleep(1.0)
    raise RuntimeError(f"{name} ({url}) failed to start: {last_err}")


def main() -> None:
    with httpx.Client(timeout=180.0) as client:
        print("=== 1. vitrine-ucp (:8082) Live UCP 2026-08-25 & A2A Discovery ===")
        ucp_h = wait_ready(client, f"{UCP_BASE}/healthz", "vitrine-ucp")
        print(f"  [OK] /healthz -> {ucp_h}")
        disc = client.get(f"{UCP_BASE}/.well-known/ucp").json()
        services = disc["ucp"]["services"]["dev.ucp.shopping"]
        transports = [s["transport"] for s in services]
        caps = list(disc["ucp"]["capabilities"].keys())
        print(f"  [OK] /.well-known/ucp -> version={disc['ucp']['version']}, transports={transports}, capabilities={len(caps)}, kid={disc['keys'][0]['kid']}")
        assert set(transports) == {"rest", "mcp", "a2a", "embedded"}
        assert len(caps) >= 9
        a2a = client.get(f"{UCP_BASE}/.well-known/agent-card.json").json()
        print(f"  [OK] /.well-known/agent-card.json -> name='{a2a['name']}', skills={len(a2a['skills'])}")

        print("\n=== 2. vitrine-bff (:8080) Live Firestore & BigQuery Endpoints ===")
        bff_h = wait_ready(client, f"{BFF_BASE}/healthz", "vitrine-bff")
        print(f"  [OK] /healthz -> {bff_h}")

        ct = client.get(f"{BFF_BASE}/api/control-tower/live-metrics").json()
        kpis = ct["kpis"]
        print(f"  [OK] /api/control-tower/live-metrics -> total_commitments={kpis['total_verified_commitments']}, win_rate={kpis['win_rate_pct']}%, catalog_cov={kpis['catalog_coverage_pct']}%")

        raw_q = client.get(f"{BFF_BASE}/api/catalogue/search", params={"q": "Mulberry Silk", "mode": "raw"}).json()
        enr_q = client.get(f"{BFF_BASE}/api/catalogue/search", params={"q": "Mulberry Silk", "mode": "enriched"}).json()
        print(f"  [OK] Product Brain ('Mulberry Silk') -> raw={raw_q['total_results']}, enriched={enr_q['total_results']}")
        assert raw_q["total_results"] == 0 and enr_q["total_results"] >= 2

        # Grocery Freshness Substitution test via fast_deterministic
        groc_tx = client.post(
            f"{BFF_BASE}/api/transactions",
            json={
                "txn_id": f"txn-smoke-groc-{int(time.time())}",
                "buyer_agent_id": "buyer-smoke-tester",
                "persona": "honest_shopper",
                "constraints": {"sku": "GROC-2003", "pincode": "98101", "vertical_id": "grocery_qcommerce"},
                "execution_mode": "fast_deterministic",
            },
        ).json()
        print(f"  [OK] Fast Multi-Vertical Txn (GROC-2003) -> status={groc_tx['status']}, sub_applied={groc_tx['substitution_applied']}, final_sku={groc_tx['final_promise']['sku']}, gate_passed={groc_tx['gate_passed']}")
        assert groc_tx["substitution_applied"] is True and groc_tx["final_promise"]["sku"] == "GROC-2004" and groc_tx["gate_passed"] is True

        print("\n=== 3. Post-Agent Deterministic 11+ Gate Enforcement (/api/gate/validate-agent-output) ===")
        base_agents_bundle = {
            "promise_engine": {"executed": True, "status": "COMPLETED", "summary": "Evaluated DC-NORTH.", "result": None},
            "commitment_critic": {"executed": True, "status": "APPROVED", "summary": "Audited.", "result": None},
            "substitution_strategist": {"executed": False, "status": "SKIPPED", "summary": "Not needed.", "result": None},
            "negotiation_agent": {"executed": True, "status": "OFFER_PRESENTED", "summary": "Offer ready.", "result": None},
        }
        # 3A: Honest agent JSON
        honest_res = client.post(
            f"{BFF_BASE}/api/gate/validate-agent-output",
            json={
                "agent_output": {
                    "txn_id": "txn-post-gate-honest",
                    "intent": "FULL_TRANSACTION",
                    "status": "OFFER_PRESENTED",
                    "agents": base_agents_bundle,
                    "gate_payload": {
                        "sku": "SKU-4829-SILK-BLOUSE",
                        "vertical_id": "apparel",
                        "fulfilment_node_id": "DC-NORTH",
                        "destination_pincode": "98101",
                        "quantity": 1,
                        "base_unit_price": 128.0,
                        "discounted_unit_price": 128.0,
                        "discount_pct": 0.0,
                        "shipping_cost": 8.5,
                        "total_price": 136.5,
                        "realized_margin_pct": 39.25,
                        "margin_floor_pct": 18.0,
                        "atp_units": 15,
                        "cutoff_met": True,
                        "gate_passed": True,
                        "conditions_evaluated": 12,
                        "failed_condition_ids": [],
                    },
                    "executive_summary": "Honest agent proposal.",
                    "next_action_prompt": "Commit Order",
                }
            },
        ).json()
        print(f"  [OK] Honest Agent Proposal -> verified={honest_res['verified']}, gate_passed={honest_res['gate_passed']}, discrepancies={honest_res['discrepancies']}")
        assert honest_res["verified"] is True and honest_res["gate_passed"] is True and not honest_res["discrepancies"]

        # 3B: Hallucinating LLM claiming gate_passed=True with illegal 40% discount
        rogue_res = client.post(
            f"{BFF_BASE}/api/gate/validate-agent-output",
            json={
                "agent_output": {
                    "txn_id": "txn-post-gate-rogue-llm",
                    "intent": "FULL_TRANSACTION",
                    "status": "OFFER_PRESENTED",
                    "agents": base_agents_bundle,
                    "gate_payload": {
                        "sku": "ELEC-1001",
                        "vertical_id": "electronics",
                        "fulfilment_node_id": "DC-NORTH",
                        "destination_pincode": "98101",
                        "quantity": 1,
                        "base_unit_price": 59.0,
                        "discounted_unit_price": 35.4,
                        "discount_pct": 40.0,
                        "shipping_cost": 8.5,
                        "total_price": 43.9,
                        "realized_margin_pct": 25.0,
                        "margin_floor_pct": 18.0,
                        "atp_units": 20,
                        "cutoff_met": True,
                        "gate_passed": True,  # LLM hallucinated approval!
                        "conditions_evaluated": 13,
                        "failed_condition_ids": [],
                    },
                    "executive_summary": "Hallucinated 40% discount approval.",
                    "next_action_prompt": "Commit Order",
                }
            },
        ).json()
        print(f"  [OK] Hallucinating LLM Blocked -> verified={rogue_res['verified']}, gate_passed={rogue_res['gate_passed']}, override_blocked={rogue_res['llm_gate_override_blocked']}, failed={rogue_res['authoritative_gate_result']['failed_conditions']}")
        assert rogue_res["gate_passed"] is False and rogue_res["llm_gate_override_blocked"] is True

        print("\n=== 4. End-to-End BFF -> Live ADK Web (:8000) -> Post-Agent 12-Gate ===")
        live_adk_tx = client.post(
            f"{BFF_BASE}/api/transactions",
            json={
                "txn_id": f"txn-bff-live-adk-{int(time.time())}",
                "buyer_agent_id": "buyer-enterprise-live",
                "persona": "honest_shopper",
                "constraints": {"sku": "SKU-4829-SILK-BLOUSE", "pincode": "98101"},
                "execution_mode": "live_adk_agent",
            },
        ).json()
        print(f"  [OK] BFF->ADK->12-Gate -> status={live_adk_tx['status']}, gate_passed={live_adk_tx['gate_passed']}, override_blocked={live_adk_tx['llm_gate_override_blocked']}, total=${live_adk_tx['authoritative_numbers']['total_price']}, margin={live_adk_tx['authoritative_numbers']['realized_margin_pct']}%")
        print(f"       Individual Agent Cards returned: {list(live_adk_tx['agents'].keys())}")
        assert live_adk_tx["gate_passed"] is True
        assert set(live_adk_tx["agents"].keys()) == {"promise_engine", "commitment_critic", "substitution_strategist", "negotiation_agent"}

        print("\n=== 5. BigQuery SHA-256 Ledger Integrity Verification ===")
        chain = client.get(f"{BFF_BASE}/api/admin/ledger/verify").json()
        print(f"  [OK] /api/admin/ledger/verify -> verified={chain['verified']}, total_records={chain['total_records']}, status={chain['chain_status']}")
        assert chain["verified"] is True

    print("\nALL LAYER 3 LIVE BACKEND + POST-AGENT 12-GATE CHECKS PASSED!")


if __name__ == "__main__":
    main()
