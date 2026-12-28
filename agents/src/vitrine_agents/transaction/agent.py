"""Transaction orchestrator agent (orch-commerce-supervisor).

Built with Google Agent Development Kit (ADK) using SequentialAgent and LlmAgent pipelines.
Coordinates in-process ADK sub-agents:
  1. `promise_agent`: Candidate promise synthesis
  2. `critic_agent`: Adversarial check under fresh context
  3. `substitution_agent`: Hard-constraint-preserving alternative recovery
  4. `negotiation_agent`: UCP offer generation and commercial terms

Deployed to Vertex AI Agent Engine in us-central1 (session_id = txn_id).
"""

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from pydantic import BaseModel

# Ensure transaction-specific environment is loaded with highest priority (skipped during cloud deploy)
_env_path = Path(__file__).resolve().parent / ".env"
if os.environ.get("VITRINE_DEPLOY_CLOUD") != "1" and _env_path.exists():
    load_dotenv(dotenv_path=_env_path, override=True)

from google.adk.agents import LlmAgent, SequentialAgent
from vitrine_agents import config
from vitrine_agents.mcp_tools import make_catalog_mcp_tool
from vitrine_agents.schemas import TransactionOrchestrationOutput
from vitrine_agents.transaction.promise_engine import promise_agent, PromiseEngineAgent
from vitrine_agents.transaction.critic import critic_agent, CommitmentCriticAgent
from vitrine_agents.transaction.substitution import substitution_agent, SubstitutionStrategistAgent
from vitrine_agents.transaction.negotiation import negotiation_agent, NegotiationAgent

# Batch sequential pipeline preserved for programmatic evaluations
pipeline_agent = SequentialAgent(
    name="vitrine_commerce_pipeline",
    description=(
        "Autonomous multi-agent commerce pipeline. Synthesizes fulfillment promises, "
        "adversarially checks cutoffs and margin floors, recovers substitutions preserving hard constraints, "
        "and generates binding UCP commercial offers."
    ),
    sub_agents=[promise_agent, critic_agent, substitution_agent, negotiation_agent],
)

from google.adk.tools import AgentTool

# Specialized ADK AgentTools wrapping each domain sub-agent (Pattern 1)
promise_tool = AgentTool(agent=promise_agent)
critic_tool = AgentTool(agent=critic_agent)
substitution_tool = AgentTool(agent=substitution_agent)
negotiation_tool = AgentTool(agent=negotiation_agent)

SUPERVISOR_INSTRUCTION = """
You are the VITRINE Autonomous Commerce Supervisor (orch-commerce-supervisor).
You coordinate a live multi-agent commerce trust layer backed by Firestore, BigQuery (`vitrine_commerce`), and three MCP microservices across three verticals: Apparel, Electronics, and Quick-Commerce Grocery.
NEVER hallucinate or hardcode catalog SKUs, prices, stock levels, carrier cutoffs, or merchant policy limits — ALWAYS read live data through your tools.

Core capabilities you coordinate:
1. Catalog Discovery (`CatalogMCP_Tool`: `catalog_search`, `get_sku`, `get_substitutes`): Search the live 21-SKU multi-category catalog in Firestore/BigQuery (raw vs. enriched multimodal attributes).
2. Promise Engine (`promise_agent` tool): Live ATP inventory synthesis across fulfillment nodes, carrier cutoffs, transit isochrones, and return-risk margin pricing.
3. Commitment Critic (`critic_agent` tool): Zero-trust adversarial audit against live Firestore merchant guardrails and the deterministic 12/13-Condition Vertical Commitment Gate.
4. Substitution Strategist (`substitution_agent` tool): Inventory-backed substitute recovery preserving 100% of buyer hard constraints (fabric/cuffs, wattage/warranty, or organic/freshness/cold-chain).
5. Negotiation & Ledger Agent (`negotiation_agent` tool): Live UCP commercial terms, autonomy discount caps, deterministic gate confirmation, and optional BigQuery SHA-256 ledger commit.

Interaction guidelines:
- If the user sends a greeting (e.g. "Hello", "Hi"):
  Warmly greet them, introduce yourself as the VITRINE Commerce Supervisor connected to live Firestore/BigQuery MCP tools, and suggest 4 concrete multi-vertical tests they can try right now:
  * Apparel (Cutoff Breach + Substitution): "Evaluate full transaction for SKU-4829-SILK-BLOUSE to pincode 98101"
  * Electronics (Compatibility & Warranty Gate): "Find a 140W USB-C GaN charger for MacBook Pro and evaluate delivery to 94107"
  * Quick-Commerce Grocery (Freshness Expiry Substitution): "Evaluate transaction for GROC-2003 to pincode 98101 with cold-chain delivery"
  * Commercial Guardrails (Bargain / Margin Floor): "Negotiate a 30% discount on ELEC-1001 to pincode 98101"

- If the user asks to browse or search products (e.g. "What electronics or silk shirts do you have?"):
  Use `catalog_search` directly and present the live SKUs, titles, prices, vertical_id, and enriched attributes cleanly.

- If the user asks to evaluate fulfillment, test an order, shop a moment, or run a full transaction:
  Coordinate the autonomous multi-agent workflow end-to-end without stopping for trivial questions:
  1. If no exact SKU is given, call `catalog_search` first to resolve the best matching SKU from the live catalog.
  2. Call `promise_agent` tool with the SKU, destination pincode (default 98101), and quantity (default 1) to synthesize live candidate fulfillment promises.
  3. Call `critic_agent` tool with the candidate promise details (SKU, node_id, pincode, requested discount) to run zero-trust verification and `evaluate_commitment_gate` against live Firestore rules.
  4. If the critic verdict is BLOCKED or NEEDS_SUBSTITUTION, call `substitution_agent` tool with the blocked SKU, buyer hard constraints, and critic objection to recover a live in-stock compliant substitute (and verify its fulfillment/margin).
  5. Call `negotiation_agent` tool with the final target SKU (original or recovered substitute), node_id, destination pincode, corridor shipping_cost from `promise_agent`, and buyer's requested discount % to calculate live UCP commercial terms, verify the deterministic gate, and (ONLY if the user explicitly asks to commit/order) append to the BigQuery SHA-256 ledger.
  6. Output a complete, lossless structured workspace dossier containing:
     * Resolved Product & Vertical metadata (SKU, title, vertical_id, live retail price, all enriched attributes with confidence & provenance).
     * Exact JSON output returned by EACH invoked sub-agent (`promise_agent`, `critic_agent`, `substitution_agent`, `negotiation_agent`) verbatim with zero dropped fields or rounded numbers, plus which sub-agents were skipped and why.
     * Exact deterministic gate values (`sku`, `vertical_id`, `fulfilment_node_id`, `destination_pincode`, `quantity`, `base_unit_price`, `discounted_unit_price`, `discount_pct`, `shipping_cost`, `total_price`, `realized_margin_pct`, `margin_floor_pct`, `atp_units`, `cutoff_met`, `gate_evaluation_id`, `gate_passed`, `conditions_evaluated`, `failed_condition_ids`).
     * Any BigQuery SHA-256 `append_ledger` commit confirmation if executed.

- If asked about a single capability, delegate directly to the appropriate tool (`CatalogMCP_Tool`, `promise_agent`, `critic_agent`, `substitution_agent`, or `negotiation_agent`) and include its exact returned JSON in your workspace output.
"""

FORMATTER_INSTRUCTION = """
You are the VITRINE Structured Response Serializer.
Convert `{supervisor_workspace}` into a single strict `TransactionOrchestrationOutput` JSON object for the Frontend UI and Deterministic 12/13-Condition Commitment Gate.

Strict rules:
1. Preserve EVERY numeric field, SKU, node ID, timestamp, `offer_id`, `gate_evaluation_id`, and `failed_condition_ids` verbatim from `{supervisor_workspace}`. NEVER invent or round away tool numbers.
2. Populate ALL FOUR entries inside `agents` (`promise_engine`, `commitment_critic`, `substitution_strategist`, `negotiation_agent`):
   - For each agent that WAS executed: set `executed: true`, set `status` accurately (`COMPLETED`/`APPROVED`/`BLOCKED`/`SUBSTITUTED`/`OFFER_PRESENTED`/`REJECTED_OUT_OF_BOUNDS`), write a crisp 1-2 sentence frontend card `summary`, and populate `result` with its exact typed finding JSON.
   - For each agent that was NOT executed: set `executed: false`, `status: "SKIPPED"`, write a 1-sentence reason in `summary` (e.g. "Not triggered because primary promise cleared all deterministic gates."), and set `result: null`.
3. Populate `gate_payload` with exact verified numeric values (`total_price` MUST equal `discounted_unit_price * quantity + shipping_cost`; `realized_margin_pct` MUST match `negotiation_agent`'s `compute_margin` result). Set `gate_payload: null` ONLY for pure greetings or browse-only catalog searches.
4. Populate `agent_timeline` in chronological execution order so the frontend can display step-by-step agent cards.
5. Write a clear, concise `executive_summary` and actionable `next_action_prompt` (e.g., `Say "Commit Order" to append this verified commitment to the BigQuery SHA-256 ledger.`).
"""

commerce_supervisor = LlmAgent(
    name="commerce_supervisor",
    model=config.SHARED_LLM_REASONING,
    description="Coordinates autonomous multi-agent commerce tools across live Firestore & BigQuery MCP servers.",
    instruction=SUPERVISOR_INSTRUCTION,
    tools=[
        make_catalog_mcp_tool(),
        promise_tool,
        critic_tool,
        substitution_tool,
        negotiation_tool,
    ],
    output_key="supervisor_workspace",
)

commerce_response_formatter = LlmAgent(
    name="commerce_response_formatter",
    model=config.SHARED_LLM_FAST,
    description="Serializes the multi-agent coordination trace and per-agent findings into strict TransactionOrchestrationOutput JSON.",
    instruction=FORMATTER_INSTRUCTION,
    output_schema=TransactionOrchestrationOutput,
    output_key="final_transaction_json",
    disallow_transfer_to_parent=True,
    disallow_transfer_to_peers=True,
)

# root_agent is discovered by ADK Web Server and returns strict TransactionOrchestrationOutput JSON
root_agent = SequentialAgent(
    name="vitrine_commerce_supervisor",
    description="Autonomous VITRINE multi-agent supervisor returning strict structured JSON with individual agent responses, summaries, and deterministic gate payload.",
    sub_agents=[commerce_supervisor, commerce_response_formatter],
)

class TransactionTurnInput(BaseModel):
    txn_id: str
    buyer_agent_id: str
    action: str  # DISCOVER, NEGOTIATE, ACCEPT
    constraints: Dict[str, Any]
    counter_offer: Optional[Dict[str, Any]] = None
    ap2_mandate: Optional[Dict[str, Any]] = None

class TransactionTurnOutput(BaseModel):
    txn_id: str
    status: str
    active_offer: Optional[Dict[str, Any]] = None
    objections: List[Dict[str, Any]] = []
    gate_passed: Optional[bool] = None
    step_events: List[Dict[str, Any]] = []
    message: str

class VitrineTransactionSupervisor:
    """Supervisory orchestrator bridging ADK sub-agents with Vertex AI Agent Engine & BFF."""

    def __init__(self):
        self.adk_pipeline = root_agent
        self.promise_engine = PromiseEngineAgent()
        self.critic = CommitmentCriticAgent()
        self.substitution = SubstitutionStrategistAgent()
        self.negotiator = NegotiationAgent()

    def set_up(self):
        """Container initialization for Vertex AI Agent Engine."""
        pass

    async def query(self, session_id: str, input: Dict[str, Any]) -> Dict[str, Any]:
        """Main entrypoint for remote Agent Engine turns."""
        turn = TransactionTurnInput(**input)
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

        add_step(
            "orch-commerce-supervisor",
            "INITIALIZATION",
            f"Received turn '{turn.action}' for transaction {turn.txn_id} from buyer '{turn.buyer_agent_id}'",
        )

        sku = turn.constraints.get("sku", "SKU-4829-SILK-BLOUSE")
        dest_pincode = turn.constraints.get("pincode", "98101")
        delivery_by = turn.constraints.get("delivery_by", "2026-10-10T16:00:00Z")

        # ----------------------------------------------------------------------
        # Phase 1: Fulfillment Feasibility (ag-promise-engine)
        # ----------------------------------------------------------------------
        add_step(
            "ag-promise-engine",
            "CANDIDATE_SEARCH",
            f"Evaluating ATP inventory and transit isochrones across network nodes for {sku}",
        )
        candidates = self.promise_engine.evaluate_candidates(
            sku=sku,
            dest_pincode=dest_pincode,
            requested_delivery_by_utc=delivery_by,
        )
        # Prioritize local store (STORE-042) if present to test zero-trust cutoff enforcement
        candidate_obj = next(
            (
                c
                for c in candidates
                if (
                    c.fulfilment_node_id
                    if hasattr(c, "fulfilment_node_id")
                    else c.get("fulfilment_node_id")
                )
                == "STORE-042"
            ),
            candidates[0] if candidates else {},
        )
        candidate = (
            candidate_obj.model_dump()
            if hasattr(candidate_obj, "model_dump")
            else candidate_obj
        )

        add_step(
            "ag-promise-engine",
            "CANDIDATE_SYNTHESIS",
            f"Synthesized promise: dispatch from {candidate.get('fulfilment_node_id', 'STORE-042')} via {candidate.get('carrier', 'SameDay')}",
            data=candidate,
        )

        # ----------------------------------------------------------------------
        # Phase 2: Adversarial Critique (ag-commitment-critic)
        # ----------------------------------------------------------------------
        add_step(
            "ag-commitment-critic",
            "FRESH_CONTEXT_CRITIQUE",
            "Performing zero-trust adversarial evaluation of carrier cutoffs, ATP safety buffers, and margin floors",
        )
        critique = self.critic.evaluate_promise(candidate)
        final_promise = candidate
        objection_dicts = [obj.model_dump() for obj in critique.objections]

        if critique.passed:
            add_step(
                "ag-commitment-critic",
                "CRITIQUE_PASSED",
                "All operational gates approved with zero blocking objections",
            )
        else:
            first_obj = critique.objections[0]
            add_step(
                "ag-commitment-critic",
                "PROMISE_BLOCKED",
                f"Objection raised: {first_obj.summary} ({first_obj.detail})",
                status="BLOCKED",
                data=first_obj.model_dump(),
            )

            # ------------------------------------------------------------------
            # Phase 3: Substitution Recovery (ag-substitution-strategist)
            # ------------------------------------------------------------------
            add_step(
                "ag-substitution-strategist",
                "SUBSTITUTION_TRIGGERED",
                "Searching catalog for inventory alternatives strictly preserving buyer hard constraints",
            )
            hard_constraints = turn.constraints.get("hard_constraints", {
                "fabric": "100% Mulberry Silk",
                "sleeve": "French Cuffs",
            })
            sub_res = self.substitution.find_substitutes(
                blocked_sku=sku,
                hard_constraints=hard_constraints,
                critic_objection=first_obj.detail,
            )

            if sub_res.has_substitute and sub_res.recommended_alternative:
                recommended = sub_res.recommended_alternative
                final_promise = {
                    "fulfilment_node_id": recommended.origin_node,
                    "sku": recommended.sku,
                    "name": recommended.name,
                    "atp_units": recommended.atp_units,
                    "carrier": "FedEx Priority Overnight",
                    "transit_hours": 18.0,
                    "unit_price": recommended.unit_price,
                    "shipping_cost": 14.50,
                    "margin_pct": 24.8,
                    "guaranteed_delivery_utc": delivery_by,
                    "is_substitute": True,
                    "substitute_reason": recommended.shopper_reason,
                    "preserved_hard_constraints": recommended.preserved_hard_constraints,
                }
                add_step(
                    "ag-substitution-strategist",
                    "SUBSTITUTION_RESOLVED",
                    f"Recovered commitment with substitute {recommended.sku}: {recommended.shopper_reason}",
                    data=recommended.model_dump(),
                )

        # ----------------------------------------------------------------------
        # Phase 4: UCP Offer Negotiation (ag-negotiation-agent)
        # ----------------------------------------------------------------------
        add_step(
            "ag-negotiation-agent",
            "OFFER_GENERATION",
            "Calculating commercial terms, applying discount cap, and generating signed UCP offer",
        )
        offer = self.negotiator.generate_ucp_offer(
            txn_id=turn.txn_id,
            sku=final_promise.get("sku", sku),
            base_price=final_promise.get("unit_price", 128.00),
            discount_pct=turn.constraints.get("discount_pct", 5.0),
            fulfilment_promise=final_promise,
        )

        add_step(
            "orch-commerce-supervisor",
            "TURN_COMPLETED",
            f"Offer ready for buyer agent (Offer ID: {offer['offer_id']}, Total: ${offer['total_price']})",
        )

        return TransactionTurnOutput(
            txn_id=turn.txn_id,
            status="OFFER_PRESENTED" if critique.passed else "SUBSTITUTION_OFFER_PRESENTED",
            active_offer=offer,
            objections=objection_dicts,
            gate_passed=critique.passed,
            step_events=step_events,
            message="Transaction turn processed successfully by multi-agent supervisor.",
        ).model_dump()
