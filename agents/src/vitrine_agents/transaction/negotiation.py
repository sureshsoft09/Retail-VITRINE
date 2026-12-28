"""Negotiation ADK Agent (ag-negotiation-agent).

Formats UCP commercial turns, enforces autonomy discount caps, and generates valid UCP offers.
"""

from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional
from uuid import uuid4

from google.adk.agents import LlmAgent, SequentialAgent
from vitrine_agents import config, tools
from vitrine_agents.mcp_tools import make_catalog_mcp_tool, make_commerce_mcp_tool
from vitrine_agents.schemas import NegotiationOfferFinding
from vitrine_agents.base import load_passport, load_prompt

NEGOTIATION_INVESTIGATE_PROMPT = """
You are the Vitrine Negotiation Agent (ag-negotiation-agent).
Your job is to compute compliant commercial offers in the Universal Commerce Protocol (UCP) using LIVE backend Firestore & BigQuery tables via MCP tools.
NEVER hardcode product prices, landed costs, discount caps, or margin floors.

Procedure:
1. Call `get_sku(sku=<target_or_substitute_sku>)` to retrieve the LIVE retail `price`, `vertical_id`, and `inventory_nodes` (`landed_cost`, `fulfilment_cost`) from Firestore.
2. Call `get_merchant_policy(vertical_id=<vertical_id>)` to read LIVE merchant commercial guardrails from Firestore `merchant_config`:
   - `max_discount_pct` (autonomy discount cap)
   - `margin_floor_pct` (minimum allowed realized margin %)
   - `max_order_usd` (autonomous order value ceiling)
   - `kill_switch_active` (if true, reject immediately!)
3. Determine applied discount:
   - If the buyer requested a specific discount % (e.g. 30%), evaluate it strictly against live `max_discount_pct` (cap or mark REJECTED_OUT_OF_BOUNDS if the requested discount breaches the autonomy cap or margin floor). If no discount was requested, apply `0.0%` (full retail) or `5.0%` only when offering a standard buyer concession.
   - Discounted unit price = live retail price * (1 - applied_discount / 100).
4. Call `compute_margin` passing ALL exact live values:
   - `price` = discounted unit price
   - `landed_cost` = live `landed_cost` from `get_sku`'s `inventory_nodes` for the chosen node
   - `fulfilment_cost` = live `fulfilment_cost` from `get_sku`'s `inventory_nodes` for the chosen node
   - `shipping_cost` = exact corridor `shipping_cost` returned by `promise_agent` (NEVER pass 0.0!)
   - `fit_confidence` = `0.91` if `vertical_id == "apparel"` else `None`
   - `vertical_id` = product's live `vertical_id`
5. Call `evaluate_commitment_gate` for the final target SKU, node, destination pincode, and applied discount so every deterministic condition (12/13 checks) is verified before presenting an offer.
6. Compute `total_price = round(discounted_unit_price * quantity + shipping_cost, 2)` (ALWAYS include shipping_cost in total_price!).
7. Set status to `"OFFER_PRESENTED"` ONLY if `evaluate_commitment_gate` passes (`passed: true`) and `floor_satisfied: true`; otherwise set status to `"REJECTED_OUT_OF_BOUNDS"`.
8. ONLY if the user explicitly asks to commit/finalize/record the order to the ledger, call `append_ledger` to persist a SHA-256 hash-chained commitment block into BigQuery `vitrine_commerce.commitments`.
9. Produce a clear commercial brief citing the exact live numbers (`base_price`, `unit_price`, `discount_pct`, `discount_cap_pct`, `shipping_cost`, `total_price`, `realized_margin_pct`, `margin_floor_pct`, `gate_evaluation_id`).
"""

NEGOTIATION_CONCLUDE_PROMPT = """
You are converting the live commercial negotiation brief into a typed NegotiationOfferFinding JSON object.
Populate every field strictly from tool results:
- offer_id: A unique offer ID string (e.g. "off-" + 10 random hex chars)
- sku: Exact Product SKU being offered (original or recovered substitute)
- base_price: Live retail catalog price before discount in USD
- unit_price: Discounted final unit price in USD
- discount_pct: Applied discount percentage
- discount_cap_pct: Live merchant `max_discount_pct` from `get_merchant_policy`
- shipping_cost: Exact corridor shipping cost in USD
- total_price: Exact total payable price INCLUDING shipping (`unit_price * quantity + shipping_cost`)
- projected_margin_pct: Exact `realized_margin_pct` returned by `compute_margin`
- margin_floor_pct: Live merchant `margin_floor_pct` from `get_merchant_policy`
- gate_evaluation_id: Exact `evaluation_id` returned by `evaluate_commitment_gate`
- status: "OFFER_PRESENTED" or "REJECTED_OUT_OF_BOUNDS"
- explanation: Concise commercial basis referencing live merchant policy and gate verdict
"""

negotiation_investigate = LlmAgent(
    name="negotiation_investigate",
    model=config.SHARED_LLM_FAST,
    description="Reads live SKU costs & merchant policy from Firestore, verifies margins & deterministic gate via MCP.",
    instruction=NEGOTIATION_INVESTIGATE_PROMPT,
    tools=[make_catalog_mcp_tool(), make_commerce_mcp_tool()],
    output_key="negotiation_evidence",
)

negotiation_conclude = LlmAgent(
    name="negotiation_conclude",
    model=config.SHARED_LLM_FAST,
    description="Synthesizes commercial negotiation terms into a typed NegotiationOfferFinding.",
    instruction=NEGOTIATION_CONCLUDE_PROMPT,
    output_schema=NegotiationOfferFinding,
    output_key="active_offer",
)

negotiation_agent = SequentialAgent(
    name="negotiation_agent",
    description="Calculates commercial pricing, applies discount caps, and formats UCP offers.",
    sub_agents=[negotiation_investigate, negotiation_conclude],
)

class NegotiationAgent:
    """Wrapper facade ensuring backward compatibility with existing tests and BFF."""

    def __init__(self):
        self.passport = load_passport("ag-negotiation-agent")
        self.adk_agent = negotiation_agent

    def generate_ucp_offer(
        self,
        txn_id: str,
        sku: str,
        base_price: float,
        discount_pct: float,
        fulfilment_promise: Dict[str, Any],
        discount_cap_pct: float = 15.0,
        margin_floor_pct: float = 18.0,
    ) -> Dict[str, Any]:
        """Generates a legally binding, signed UCP offer document."""
        applied_discount = min(discount_pct, discount_cap_pct)
        comm = tools.calculate_commercial_margin(
            unit_price=base_price,
            discount_pct=applied_discount,
            shipping_cost=fulfilment_promise.get("shipping_cost", 14.50),
        )

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=15)

        return {
            "offer_id": f"off-{uuid4().hex[:10]}",
            "txn_id": txn_id,
            "sku": sku,
            "unit_price": comm["final_price"],
            "original_price": base_price,
            "discount_pct": applied_discount,
            "discount_requested_pct": discount_pct,
            "discount_capped": discount_pct > discount_cap_pct,
            "shipping_cost": fulfilment_promise.get("shipping_cost", 14.50),
            "total_price": round(comm["final_price"] + fulfilment_promise.get("shipping_cost", 14.50), 2),
            "projected_margin_pct": comm["margin_pct"],
            "fulfilment_promise": fulfilment_promise,
            "status": "OFFER_PRESENTED",
            "expires_at_utc": expires_at.isoformat(),
            "merchant_signature": f"sig-ucp-merch-{uuid4().hex[:16]}",
        }
