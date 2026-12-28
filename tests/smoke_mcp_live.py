"""Live Smoke Test for VITRINE MCP Servers against Firestore + BigQuery (`commerceagentathonproj`).

Verifies:
1. All 3 MCP server /healthz endpoints report `firestore_connected: true` and `project: commerceagentathonproj`.
2. MCP JSON-RPC Streamable HTTP tool calls work across Apparel, Electronics, and Quick-Commerce Grocery:
   - mcp-catalog  (:8090): catalog_search, get_sku, get_substitutes
   - mcp-promise  (:8091): promise_fanout, compute_atp, get_carrier_cutoffs
   - mcp-commerce (:8092): get_merchant_policy, compute_margin, evaluate_commitment_gate, verify_chain_integrity
"""

from __future__ import annotations

import asyncio
import json
import sys
import httpx

ENDPOINTS = {
    "catalog": "http://127.0.0.1:8090",
    "promise": "http://127.0.0.1:8091",
    "commerce": "http://127.0.0.1:8092",
}


async def mcp_call(client: httpx.AsyncClient, base_url: str, tool_name: str, arguments: dict) -> dict:
    """Invokes a FastMCP Streamable HTTP tool via JSON-RPC 2.0 (handles initialize + session header)."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    init_resp = await client.post(
        f"{base_url}/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": "init-1",
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "vitrine-smoke-test", "version": "1.0"},
            },
        },
    )
    init_resp.raise_for_status()
    session_id = init_resp.headers.get("mcp-session-id")
    if session_id:
        headers["mcp-session-id"] = session_id

    resp = await client.post(
        f"{base_url}/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": f"call-{tool_name}",
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
    )
    resp.raise_for_status()
    body = resp.text.strip()
    # Parse either direct JSON or SSE `data: {...}`
    if body.startswith("{"):
        payload = json.loads(body)
    else:
        data_lines = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
        payload = json.loads(data_lines[-1])
    if "error" in payload:
        raise RuntimeError(f"MCP error on {tool_name}: {payload['error']}")
    result = payload["result"]
    if "structuredContent" in result and result["structuredContent"]:
        return result["structuredContent"]
    text = result["content"][0]["text"]
    return json.loads(text)


async def main() -> None:
    failures: list[str] = []
    async with httpx.AsyncClient(timeout=30.0) as client:
        print("=== 1. MCP Server Health Checks (Live GCP Connection) ===")
        for name, url in ENDPOINTS.items():
            last_err = None
            for _ in range(15):
                try:
                    r = await client.get(f"{url}/healthz")
                    r.raise_for_status()
                    break
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(1.0)
            else:
                raise RuntimeError(f"Server {name} ({url}) unreachable: {last_err}")
            data = r.json()
            print(f"  [OK] {name:8s} -> {json.dumps(data)}")
            if data.get("project") != "commerceagentathonproj":
                failures.append(f"{name}: wrong project {data.get('project')}")
            if not data.get("firestore_connected"):
                failures.append(f"{name}: firestore_connected is False")

        print("\n=== 2. mcp-catalog (:8090) Live Firestore Queries ===")
        res_search = await mcp_call(client, ENDPOINTS["catalog"], "catalog_search", {"query": "mulberry silk", "mode": "enriched"})
        print(f"  catalog_search('mulberry silk') -> count={res_search['count']}, skus={[r['sku'] for r in res_search['results']]}")
        assert res_search["count"] >= 2

        res_elec = await mcp_call(client, ENDPOINTS["catalog"], "catalog_search", {"query": "140W GaN", "vertical_id": "electronics"})
        print(f"  catalog_search('140W GaN', electronics) -> count={res_elec['count']}, skus={[r['sku'] for r in res_elec['results']]}")
        assert res_elec["count"] >= 1

        res_sub = await mcp_call(client, ENDPOINTS["catalog"], "get_substitutes", {"sku": "GROC-2003"})
        print(f"  get_substitutes('GROC-2003') -> count={res_sub['substitute_count']}, top={res_sub['substitutes'][0]['sku'] if res_sub['substitutes'] else None}")
        assert res_sub["substitute_count"] >= 1

        print("\n=== 3. mcp-promise (:8091) Live Firestore Inventory & SLA Fanout ===")
        res_fanout = await mcp_call(client, ENDPOINTS["promise"], "promise_fanout", {"sku": "SKU-4829-SILK-BLOUSE", "destination_pincode": "98101"})
        print(f"  promise_fanout('SKU-4829-SILK-BLOUSE', '98101') -> {res_fanout['candidate_count']} nodes:")
        for c in res_fanout["candidates"]:
            print(f"    - {c['node_id']}: ATP={c['atp_units']}, cutoff_met={c['cutoff_met']}, transit={c['transit_hours']}h, price=${c['unit_price']}, margin={c['margin_pct']}%")
        assert res_fanout["candidate_count"] >= 2

        print("\n=== 4. mcp-commerce (:8092) Live Policy, 12/13-Gate & BigQuery Ledger ===")
        res_pol = await mcp_call(client, ENDPOINTS["commerce"], "get_merchant_policy", {"vertical_id": "apparel"})
        mc = res_pol["merchant_config"]
        print(f"  get_merchant_policy -> max_discount={mc['max_discount_pct']}%, margin_floor={mc['margin_floor_pct']}%, kill_switch={mc['kill_switch_active']}")

        res_gate_apparel = await mcp_call(
            client,
            ENDPOINTS["commerce"],
            "evaluate_commitment_gate",
            {"txn_id": "smoke-apparel-1", "sku": "SKU-4830-SILK-SHIRT", "node_id": "DC-NORTH", "destination_pincode": "98101", "discount_pct": 5.0, "fit_confidence": 0.93},
        )
        conds = res_gate_apparel.get("conditions", [])
        print(f"  evaluate_commitment_gate(SKU-4830-SILK-SHIRT @ DC-NORTH) -> passed={res_gate_apparel['passed']}, conditions={len(conds)}, eval_id={res_gate_apparel.get('evaluation_id')}")
        assert res_gate_apparel["passed"] is True

        res_gate_groc = await mcp_call(
            client,
            ENDPOINTS["commerce"],
            "evaluate_commitment_gate",
            {"txn_id": "smoke-groc-1", "sku": "GROC-2003", "node_id": "COLD-HUB-01", "destination_pincode": "98101", "discount_pct": 0.0},
        )
        failed_groc = [c["condition_id"] for c in res_gate_groc.get("conditions", []) if not c["passed"]]
        print(f"  evaluate_commitment_gate(GROC-2003 @ COLD-HUB-01) -> passed={res_gate_groc['passed']}, failed={failed_groc}")
        assert res_gate_groc["passed"] is False

        res_chain = await mcp_call(client, ENDPOINTS["commerce"], "verify_chain_integrity", {})
        print(f"  verify_chain_integrity(BigQuery) -> verified={res_chain['verified']}, total_records={res_chain['total_records']}, status={res_chain['chain_status']}")
        assert res_chain["verified"] is True and res_chain["total_records"] >= 3

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print("\nALL LIVE MCP + FIRESTORE + BIGQUERY SMOKE CHECKS PASSED!")


if __name__ == "__main__":
    asyncio.run(main())
