"""Headless External Buyer Agent CLI (Agent-to-Agent UCP 2026-08-25 + AP2 Demo).

Demonstrates zero-UI Agent-to-Agent commerce against a live VITRINE UCP endpoint:
  1. GET /.well-known/ucp -> validates BusinessSchema + extracts EC P-256 merchant JWK
  2. MCP search_catalog   -> discovers enriched SKU across Apparel/Electronics/Grocery
  3. MCP create_checkout  -> invokes VITRINE multi-agent pipeline + 12-Gate + receives ES256 Detached JWS
  4. AP2Handler           -> verifies merchant JWS & signs real SD-JWT CheckoutMandate + PaymentMandate
  5. MCP complete_checkout-> settles purchase & appends SHA-256 block to BigQuery Ledger

Usage:
    python Src/agents/buyer_agent_cli.py --url http://127.0.0.1:8080 --query "Mulberry Silk"
    python Src/agents/buyer_agent_cli.py --url http://127.0.0.1:8080 --query "100W GaN" --attack tamper
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

_SRC_ROOT = Path(__file__).resolve().parent.parent
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from backend.app.ucp.ap2_handler import AP2Handler
from backend.app.ucp.client import UCPClient


async def run_buyer_agent(merchant_url: str, query: str, attack: str = "none") -> None:
    wallet = AP2Handler()
    client = UCPClient(
        platform_keys=[wallet.public_key],
        platform_profile="https://external-buyer-agent.example/.well-known/ucp",
    )
    try:
        print(f"\n[1/5] Discovering UCP Profile: {merchant_url}/.well-known/ucp")
        info = await client.discover(merchant_url)
        print(f"      UCP Version: {info['ucp_version']}")
        print(f"      Transports : {', '.join(info['transports'])}")
        print(f"      Capabilities: {len(info['capabilities'])} declared (including VITRINE extensions)")
        print(f"      Merchant JWK: kid={info['keys'][0]['kid']} ({info['keys'][0]['kty']}/{info['keys'][0]['crv']})")

        print(f"\n[2/5] Searching Catalog via MCP JSON-RPC 2.0 (query='{query}')...")
        search_res = await client.mcp_call(merchant_url, "search_catalog", {"catalog": {"query": query}})
        products = search_res.get("products", [])
        if not products:
            print("      No products found.")
            return
        chosen = products[0]
        variant = chosen["variants"][0]
        print(f"      Matched: {chosen['id']} — {chosen['title']} ({variant['price']['amount']/100:.2f} {variant['price']['currency']})")

        print(f"\n[3/5] Creating UCP Checkout (triggers VITRINE Promise Engine + Critic + 12-Gate)...")
        checkout = await client.mcp_call(merchant_url, "create_checkout", {
            "checkout": {
                "line_items": [{"item": {"id": variant["id"]}, "quantity": 1}],
                "context": {"address_country": "US", "currency": "USD", "postal_code": "98101"},
            }
        })
        checkout_id = checkout["id"]
        total_minor = next(t["amount"] for t in checkout["totals"] if t["type"] == "total")
        print(f"      Checkout ID: {checkout_id} | Status: {checkout['status']} | Total: ${total_minor/100:.2f}")
        print(f"      Merchant Detached JWS: {checkout['ap2']['merchant_authorization'][:48]}...")

        print("\n[4/5] Verifying Merchant ES256 Signature & Signing AP2 SD-JWT Mandates...")
        checkout_jwt = wallet.verify_merchant_authorization(checkout, info["keys"])
        if not checkout_jwt:
            print("      ERROR: Merchant signature verification failed!")
            return
        print("      Merchant signature VALID (price & promise cryptographically locked).")

        tamper_amt = max(1, total_minor - 100) if attack == "tamper" else None
        forged = attack == "forged"
        cm_token, pm_token, checkout_hash = wallet.create_mandates(
            checkout, checkout_jwt, info["name"], tamper_amount_minor=tamper_amt, use_forged_key=forged
        )
        print(f"      Signed CheckoutMandate & PaymentMandate (checkout_hash={checkout_hash[:16]}...)")

        print("\n[5/5] Completing UCP Checkout with AP2 Mandates...")
        result = await client.mcp_call(merchant_url, "complete_checkout", {
            "id": checkout_id,
            "checkout": {
                "payment": {
                    "instruments": [{
                        "id": "vitrine_wallet_card_1",
                        "handler_id": info["payment_handlers"][0],
                        "type": "card",
                        "selected": True,
                        "credential": {
                            "type": "ap2_payment_mandate",
                            "token": pm_token,
                        },
                    }]
                },
                "ap2": {"checkout_mandate": cm_token},
            },
        })
        print(f"      SUCCESS! Status={result['status']} | Order ID={result['order']['id']}")
        print(f"      Receipt URL={result['order']['permalink_url']}")

        if attack == "replay":
            print("\n[ATTACK TEST] Replaying identical AP2 mandate to test anti-replay defense...")
            try:
                await client.mcp_call(merchant_url, "complete_checkout", {
                    "id": checkout_id,
                    "checkout": {
                        "payment": {
                            "instruments": [{
                                "id": "vitrine_wallet_card_1",
                                "handler_id": info["payment_handlers"][0],
                                "type": "card",
                                "selected": True,
                                "credential": {"type": "ap2_payment_mandate", "token": pm_token},
                            }]
                        },
                        "ap2": {"checkout_mandate": cm_token},
                    },
                })
            except Exception as exc:
                print(f"      REPLAY BLOCKED AS EXPECTED: {exc}")
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VITRINE Headless UCP 2026-08-25 + AP2 Buyer Agent")
    parser.add_argument("--url", default="http://127.0.0.1:8080", help="Target UCP server URL")
    parser.add_argument("--query", default="Mulberry Silk", help="Product search query")
    parser.add_argument("--attack", choices=["none", "tamper", "forged", "replay"], default="none")
    args = parser.parse_args()
    asyncio.run(run_buyer_agent(args.url, args.query, args.attack))
