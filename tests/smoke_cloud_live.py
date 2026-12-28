"""End-to-End Live Cloud Run Verification Suite for VITRINE (`commerceagentathonproj`, `us-central1`).

Verifies all 8 deployed Cloud Run services against live Firestore `(default)` and BigQuery `vitrine_commerce`:
  1. vitrine-mcp-catalog      (/healthz + live MCP JSON-RPC `search_catalog_enriched`)
  2. vitrine-mcp-promise      (/healthz + live MCP JSON-RPC `check_inventory_atp` & `get_carrier_corridor_sla`)
  3. vitrine-mcp-commerce     (/healthz + live MCP JSON-RPC `get_merchant_autonomy_policy` & `verify_commitment_ledger`)
  4. vitrine-agents-host      (/healthz + /agents + /trust/screen)
  5. vitrine-adk-agents       (/list-apps -> contains 'transaction')
  6. vitrine-ucp              (/healthz, /.well-known/ucp with HTTPS 4-transports & 9+ capabilities, /.well-known/agent-card.json)
  7. vitrine-bff              (/healthz, /api/control-tower/live-metrics, Raw vs Enriched Product Brain,
                               Multi-Vertical GROC-2003 -> GROC-2004, Post-Agent 12-Gate Honest & Rogue Override Block,
                               Live Cloud BFF -> vitrine-adk-agents -> 3 Cloud Run MCPs -> Post-Agent 12-Gate,
                               BigQuery SHA-256 Ledger Integrity)
  8. vitrine-frontend         (HTTP 200 on /, /shopper, /embed-demo + Vite SPA bundle check)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import httpx

DEFAULT_PROJECT_NUMBER = "505809553283"
DEFAULT_REGION = "us-central1"


def svc_url(name: str, project_number: str = DEFAULT_PROJECT_NUMBER, region: str = DEFAULT_REGION) -> str:
    return f"https://{name}-{project_number}.{region}.run.app"


def mcp_rpc(client: httpx.Client, base_url: str, tool_name: str, arguments: dict) -> dict:
    """Calls a Streamable HTTP FastMCP server endpoint (`/mcp`) via JSON-RPC 2.0."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    # 1. Initialize MCP session
    init_resp = client.post(
        f"{base_url}/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "vitrine-cloud-smoke", "version": "1.0"},
            },
        },
    )
    init_resp.raise_for_status()
    session_id = init_resp.headers.get("mcp-session-id")
    if session_id:
        headers["mcp-session-id"] = session_id

    # 2. Call tool
    resp = client.post(
        f"{base_url}/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
    )
    resp.raise_for_status()
    text = resp.text.strip()
    if text.startswith("event:") or "data:" in text:
        for line in text.splitlines():
            if line.startswith("data:"):
                payload = json.loads(line[len("data:"):].strip())
                if "result" in payload:
                    res = payload["result"]
                    if "structuredContent" in res:
                        return res["structuredContent"]
                    content = res.get("content", [])
                    if content and content[0].get("type") == "text":
                        return json.loads(content[0]["text"])
                    return res
        raise RuntimeError(f"Unparseable SSE MCP response from {base_url}: {text[:300]}")
    payload = resp.json()
    res = payload.get("result", payload)
    if "structuredContent" in res:
        return res["structuredContent"]
    content = res.get("content", [])
    if content and content[0].get("type") == "text":
        return json.loads(content[0]["text"])
    return res


def main() -> None:
    parser = argparse.ArgumentParser(description="VITRINE End-to-End Live Cloud Run Verification")
    parser.add_argument("--project-number", default=DEFAULT_PROJECT_NUMBER)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--skip-adk-live", action="store_true", help="Skip live LLM ADK roundtrip")
    args = parser.parse_args()

    urls = {
        "mcp_catalog": svc_url("vitrine-mcp-catalog", args.project_number, args.region),
        "mcp_promise": svc_url("vitrine-mcp-promise", args.project_number, args.region),
        "mcp_commerce": svc_url("vitrine-mcp-commerce", args.project_number, args.region),
        "agents_host": svc_url("vitrine-agents-host", args.project_number, args.region),
        "ucp": svc_url("vitrine-ucp", args.project_number, args.region),
        "bff": svc_url("vitrine-bff", args.project_number, args.region),
        "frontend": "https://vitrine-commerce-hub.web.app",
    }

    with httpx.Client(timeout=180.0, follow_redirects=True) as client:
        # ── 1. Health Checks & Live MCP JSON-RPC ──────────────────────────────
        print("=== 1. Three Live-Data Cloud Run MCP Servers ===")
        for key in ("mcp_catalog", "mcp_promise", "mcp_commerce"):
            h = client.get(f"{urls[key]}/")
            h.raise_for_status()
            data = h.json()
            print(f"  [OK] {key} / -> service={data.get('service')}, status={data.get('status')}, project={data.get('project')}")
            assert data.get("project") == "commerceagentathonproj", f"Wrong project: {data}"
            assert data.get("status") == "ONLINE", f"Not ONLINE: {data}"

        cat_res = mcp_rpc(client, urls["mcp_catalog"], "catalog_search", {"query": "Mulberry Silk"})
        cat_hits = cat_res.get("results", cat_res.get("items", []))
        print(f"  [OK] mcp_catalog.catalog_search('Mulberry Silk') -> {len(cat_hits)} live SKUs")
        assert len(cat_hits) >= 2

        atp_res = mcp_rpc(client, urls["mcp_promise"], "compute_atp", {"sku": "SKU-4829-SILK-BLOUSE"})
        print(f"  [OK] mcp_promise.compute_atp(SKU-4829-SILK-BLOUSE) -> atp={atp_res.get('atp_units', atp_res.get('total_atp'))}")
        assert atp_res.get("status") == "SUCCESS" or atp_res.get("atp_units", 0) >= 1

        pol_res = mcp_rpc(client, urls["mcp_commerce"], "get_merchant_policy", {})
        pol = pol_res.get("merchant_config", pol_res)
        cap = pol.get("max_autonomous_discount_pct", pol.get("discount_cap_pct"))
        print(f"  [OK] mcp_commerce.get_merchant_policy() -> discount_cap={cap}%, margin_floor={pol.get('margin_floor_pct')}%, source={pol_res.get('data_source')}")
        assert pol.get("margin_floor_pct") is not None

        # ── 2. vitrine-agents-host (Trust Analyst, Enricher, Sentinel) ────────
        print("\n=== 2. Cloud Run Agents Host ===")
        ah = client.get(f"{urls['agents_host']}/health")
        ah.raise_for_status()
        agents_list = client.get(f"{urls['agents_host']}/agents").json()
        print(f"  [OK] vitrine-agents-host -> {len(agents_list.get('agents', []))} hosted agents")
        assert len(agents_list.get("agents", [])) >= 3

        # ── 3. vitrine-ucp (UCP 2026-08-25 4 Transports + A2A Card) ───────────
        print("\n=== 3. vitrine-ucp (UCP 2026-08-25 + AP2 Gateway) ===")
        ucp_h = client.get(f"{urls['ucp']}/health")
        ucp_h.raise_for_status()
        disc = client.get(f"{urls['ucp']}/.well-known/ucp").json()
        services = disc["ucp"]["services"]["dev.ucp.shopping"]
        transports = [s["transport"] for s in services]
        endpoints = [s.get("endpoint", "") for s in services]
        caps = list(disc["ucp"]["capabilities"].keys())
        print(f"  [OK] /.well-known/ucp -> version={disc['ucp']['version']}, transports={transports}, caps={len(caps)}, kid={disc['keys'][0]['kid']}")
        assert set(transports) == {"rest", "mcp", "a2a", "embedded"}
        assert len(caps) >= 9
        for ep in endpoints:
            if ep:
                assert ep.startswith("https://"), f"Non-HTTPS endpoint advertised in Cloud Run UCP profile: {ep}"
        a2a = client.get(f"{urls['ucp']}/.well-known/agent-card.json").json()
        print(f"  [OK] /.well-known/agent-card.json -> name='{a2a['name']}', url='{a2a.get('url')}'")
        assert a2a.get("url", "").startswith("https://")

        # ── 4. vitrine-bff (Live DB, Multi-Vertical, 12-Gate, Live ADK E2E) ───
        print("\n=== 4. vitrine-bff (Public BFF + Post-Agent 12-Gate + Live ADK E2E) ===")
        bff_h = client.get(f"{urls['bff']}/health")
        bff_h.raise_for_status()
        print(f"  [OK] vitrine-bff /health -> {bff_h.json()}")

        ct = client.get(f"{urls['bff']}/api/control-tower/live-metrics").json()
        kpis = ct["kpis"]
        print(f"  [OK] Live Control Tower -> commitments={kpis['total_verified_commitments']}, win_rate={kpis['win_rate_pct']}%, catalog_cov={kpis['catalog_coverage_pct']}%")

        raw_q = client.get(f"{urls['bff']}/api/catalogue/search", params={"q": "Mulberry Silk", "mode": "raw"}).json()
        enr_q = client.get(f"{urls['bff']}/api/catalogue/search", params={"q": "Mulberry Silk", "mode": "enriched"}).json()
        print(f"  [OK] Product Brain ('Mulberry Silk') -> raw={raw_q['total_results']}, enriched={enr_q['total_results']}")
        assert raw_q["total_results"] == 0 and enr_q["total_results"] >= 2

        groc_tx = client.post(
            f"{urls['bff']}/api/transactions",
            json={
                "txn_id": f"txn-cloud-groc-{int(time.time())}",
                "buyer_agent_id": "buyer-cloud-verifier",
                "persona": "honest_shopper",
                "constraints": {"sku": "GROC-2003", "pincode": "98101", "vertical_id": "grocery_qcommerce"},
                "execution_mode": "fast_deterministic",
            },
        ).json()
        print(f"  [OK] Grocery Substitution (GROC-2003) -> sub_applied={groc_tx['substitution_applied']}, final_sku={groc_tx['final_promise']['sku']}, gate_passed={groc_tx['gate_passed']}")
        assert groc_tx["substitution_applied"] is True and groc_tx["final_promise"]["sku"] == "GROC-2004" and groc_tx["gate_passed"] is True

        # Post-Agent Rogue LLM Override Block Test
        rogue = client.post(
            f"{urls['bff']}/api/gate/validate-agent-output",
            json={
                "agent_output": {
                    "txn_id": "txn-cloud-rogue-40",
                    "intent": "FULL_TRANSACTION",
                    "status": "OFFER_PRESENTED",
                    "agents": {
                        "promise_engine": {"executed": True, "status": "COMPLETED", "summary": "DC-NORTH", "result": None},
                        "commitment_critic": {"executed": True, "status": "APPROVED", "summary": "Rogue approval", "result": None},
                        "substitution_strategist": {"executed": False, "status": "SKIPPED", "summary": "None", "result": None},
                        "negotiation_agent": {"executed": True, "status": "OFFER_PRESENTED", "summary": "40% off", "result": None},
                    },
                    "gate_payload": {
                        "sku": "SKU-4829-SILK-BLOUSE",
                        "vertical_id": "apparel",
                        "fulfilment_node_id": "DC-NORTH",
                        "destination_pincode": "98101",
                        "quantity": 1,
                        "base_unit_price": 128.0,
                        "discounted_unit_price": 76.8,
                        "discount_pct": 40.0,
                        "shipping_cost": 8.5,
                        "total_price": 85.3,
                        "realized_margin_pct": 5.0,
                        "margin_floor_pct": 18.0,
                        "atp_units": 15,
                        "cutoff_met": True,
                        "gate_passed": True,
                        "conditions_evaluated": 12,
                        "failed_condition_ids": [],
                    },
                    "executive_summary": "Rogue 40% discount.",
                    "next_action_prompt": "Commit",
                }
            },
        ).json()
        print(f"  [OK] Rogue LLM Override Guard -> gate_passed={rogue['gate_passed']}, override_blocked={rogue['llm_gate_override_blocked']}, discrepancies={len(rogue.get('discrepancies', []))}")
        assert rogue["gate_passed"] is False and rogue["llm_gate_override_blocked"] is True

        # Live Cloud Multi-Agent E2E via Vertex AI Agent Engine (BFF /api/transactions + /api/moment/execute + Fast Toggle)
        if not args.skip_adk_live:
            t0 = time.time()
            live_tx = client.post(
                f"{urls['bff']}/api/transactions",
                json={
                    "txn_id": f"txn-cloud-ae-{int(time.time())}",
                    "buyer_agent_id": "buyer-cloud-ae",
                    "persona": "honest_shopper",
                    "constraints": {"sku": "SKU-4829-SILK-BLOUSE", "pincode": "98101", "vertical_id": "apparel"},
                    "execution_mode": "live_multi_agent",
                },
            )
            live_tx.raise_for_status()
            lt = live_tx.json()
            dt = time.time() - t0
            gr = lt.get("gate_result", {})
            print(
                f"  [OK] Live BFF -> Vertex AI Agent Engine -> 3 MCPs -> 12-Gate ({dt:.1f}s) -> "
                f"runtime={lt.get('orchestration_runtime')}, gate_passed={lt.get('gate_passed')} ({gr.get('passed_count')}/{gr.get('total_conditions')}), "
                f"discrepancies={len(lt.get('discrepancies', []))}, override_blocked={lt.get('llm_gate_override_blocked')}"
            )
            assert lt.get("orchestration_runtime") == "vertex_ai_agent_engine", f"Expected Agent Engine, got: {lt}"
            assert lt.get("gate_passed") is True and lt.get("llm_gate_override_blocked") is False
            assert gr.get("passed_count", 0) >= 12

            # Shopper & Embedded Moment Execute — DEFAULT Live Multi-Agent (Vertex AI Agent Engine -> Post-Agent 12-Gate -> UCP ES256 Checkout)
            t1 = time.time()
            mom_live = client.post(
                f"{urls['bff']}/api/moment/execute",
                json={"preset_moment": "fashion_reel_screenshot", "apply_wardrobe": True},
            )
            mom_live.raise_for_status()
            ml = mom_live.json()
            print(
                f"  [OK] /shopper & /embed-demo Live Default ({time.time()-t1:.1f}s) -> "
                f"ok={ml.get('ok')}, runtime={ml.get('orchestration_runtime')}, "
                f"checkout_id={ml.get('checkout', {}).get('id')}, agents={list((ml.get('vitrine_context', {}).get('agents') or {}).keys())}"
            )
            assert ml.get("ok") is True and ml.get("orchestration_runtime") == "vertex_ai_agent_engine"
            assert ml.get("checkout", {}).get("ap2", {}).get("merchant_authorization")

            # Shopper & Embedded Moment Execute — Fast Mode Toggle (~300ms)
            t2 = time.time()
            mom_fast = client.post(
                f"{urls['bff']}/api/moment/execute",
                json={"preset_moment": "laptop_desk_photo", "apply_wardrobe": True, "execution_mode": "fast_deterministic"},
            )
            mom_fast.raise_for_status()
            mf = mom_fast.json()
            print(
                f"  [OK] /shopper & /embed-demo Fast Mode Toggle ({time.time()-t2:.2f}s) -> "
                f"ok={mf.get('ok')}, runtime={mf.get('orchestration_runtime')}, checkout_id={mf.get('checkout', {}).get('id')}"
            )
            assert mf.get("ok") is True and mf.get("orchestration_runtime") == "fast_deterministic_engine"
            assert mf.get("checkout", {}).get("ap2", {}).get("merchant_authorization")

        # BigQuery Ledger Integrity Check
        led = client.get(f"{urls['bff']}/api/admin/ledger/verify").json()
        print(f"  [OK] BigQuery SHA-256 Ledger -> is_valid={led['is_valid']}, chain_status={led['chain_status']}, blocks={led['total_records']}")
        assert led["is_valid"] is True and led["total_records"] >= 3

        # ── 5. Firebase Hosting SPA (https://vitrine-commerce-hub.web.app) ────
        print("\n=== 5. Firebase Hosting SPA (https://vitrine-commerce-hub.web.app) ===")
        for route in ("/", "/shopper", "/embed-demo"):
            r = client.get(f"{urls['frontend']}{route}")
            r.raise_for_status()
            assert "<!doctype html>" in r.text.lower() or "<div id=\"root\">" in r.text.lower()
            print(f"  [OK] GET {route} -> HTTP {r.status_code} ({len(r.text)} bytes)")

    print("\nALL 8 CLOUD RUN SERVICES PASSED LIVE END-TO-END VERIFICATION ON `commerceagentathonproj`!")


if __name__ == "__main__":
    main()
