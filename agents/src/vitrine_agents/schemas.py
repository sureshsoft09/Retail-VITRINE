"""Structured outputs for Google ADK agents in VITRINE.

Both the reasoning pipeline and downstream services (BFF, UCP, Gate) depend on these shapes.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

# ------------------------------------------------------------------------------
# Promise Engine Schemas
# ------------------------------------------------------------------------------

class EvaluatedNodeSummary(BaseModel):
    """Summary of an individual fulfillment node evaluated during promise_fanout."""
    node_id: str = Field(description="Fulfillment node ID (e.g. STORE-042, DC-NORTH, COLD-HUB-01).")
    carrier_id: str = Field(description="Carrier identifier for this corridor.")
    atp_units: int = Field(ge=0, description="Available-to-promise stock at this node.")
    transit_hours: float = Field(ge=0.0, description="Estimated transit time in hours.")
    shipping_cost: float = Field(ge=0.0, description="Corridor shipping cost in USD.")
    carrier_cutoff: str = Field(description="ISO-8601 UTC dispatch cutoff timestamp.")
    cutoff_met: bool = Field(description="True if current time is before carrier dispatch cutoff.")
    margin_pct: float = Field(description="Computed net margin percentage for this node.")
    freshness_days_remaining: Optional[int] = Field(default=None, description="Remaining freshness days (grocery only).")
    cold_chain_capable: bool = Field(default=False, description="True if corridor supports cold-chain transport.")


class CandidatePromiseFinding(BaseModel):
    """Feasible fulfillment commitment synthesised from network nodes."""
    fulfilment_node_id: str = Field(description="Selected origin store or warehouse node ID (e.g. STORE-042, DC-NORTH).")
    sku: str = Field(description="Fulfilled product SKU identifier.")
    atp_units: int = Field(ge=0, description="Available to promise inventory at candidate node.")
    transit_hours: float = Field(ge=0.0, description="Estimated transit time in decimal hours.")
    carrier: str = Field(description="Selected carrier (e.g. FedEx-Express, SameDay-Local).")
    carrier_cutoff: str = Field(description="ISO 8601 UTC timestamp of carrier dispatch cutoff window.")
    cutoff_met: bool = Field(default=True, description="Whether the selected node met its dispatch cutoff.")
    unit_price: float = Field(ge=0.0, description="Base unit price for product in USD.")
    shipping_cost: float = Field(ge=0.0, description="Shipping cost in USD.")
    margin_pct: float = Field(description="Net profit margin percentage after landed, fulfillment, shipping, and return-risk costs.")
    guaranteed_delivery_utc: str = Field(description="Guaranteed SLA delivery window in ISO 8601 UTC.")
    confidence: float = Field(ge=0.0, le=1.0, description="Algorithmic confidence in promise feasibility.")
    evaluated_nodes: List[EvaluatedNodeSummary] = Field(default_factory=list, description="All fulfillment nodes evaluated via promise_fanout.")

# ------------------------------------------------------------------------------
# Commitment Critic Schemas
# ------------------------------------------------------------------------------

CriticVerdict = Literal["APPROVED", "BLOCKED", "NEEDS_SUBSTITUTION"]

class ObjectionFinding(BaseModel):
    """Specific objection raised during adversarial critique."""
    condition_id: str = Field(description="Condition identifier (e.g. COND_01_CARRIER_CUTOFF, COND_02_ATP_SAFETY_STOCK).")
    summary: str = Field(description="Succinct 1-sentence objection summary.")
    detail: str = Field(description="Exact numeric discrepancy, cutoff delta, or margin breach detail.")
    blocking: bool = Field(default=True, description="Whether this objection blocks commitment execution.")
    suggested_resolution: str = Field(description="Actionable remediation path for substitution strategist.")

class CritiqueFinding(BaseModel):
    """Adversarial ruling from Commitment Critic with fresh context."""
    verdict: CriticVerdict = Field(description="Overall critique verdict.")
    passed: bool = Field(description="True only when zero blocking objections exist.")
    objections: List[ObjectionFinding] = Field(default_factory=list, description="List of raised objections.")
    evaluation_id: str = Field(description="Cryptographic evaluation ID referencing calculator state.")
    audit_notes: str = Field(description="Fresh context audit notes establishing why checks were rerun.")

# ------------------------------------------------------------------------------
# Substitution Strategist Schemas
# ------------------------------------------------------------------------------

class SubstitutionFinding(BaseModel):
    """Recovered substitute preserving all buyer hard constraints."""
    has_substitute: bool = Field(description="True if an alternative satisfying hard constraints was discovered.")
    substitute_sku: Optional[str] = Field(default=None, description="Recommended alternative product SKU.")
    substitute_name: Optional[str] = Field(default=None, description="Display title for substitute.")
    shopper_reason: Optional[str] = Field(default=None, description="Clear, customer-facing reason explaining substitution.")
    preserved_hard_constraints: List[str] = Field(default_factory=list, description="List of hard constraints verified as 100% preserved.")
    origin_node: Optional[str] = Field(default=None, description="Fulfillment node fulfilling substitute.")
    atp_units: Optional[int] = Field(default=None, description="Inventory depth for substitute.")
    price_delta: float = Field(default=0.0, description="Price difference relative to original requested item.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

# ------------------------------------------------------------------------------
# Negotiation Agent Schemas
# ------------------------------------------------------------------------------

class NegotiationOfferFinding(BaseModel):
    """Commercial offer formatted for UCP protocol turn."""
    offer_id: str = Field(description="Unique UCP offer ID.")
    sku: str = Field(description="Product SKU.")
    base_price: float = Field(default=0.0, description="Original catalog retail unit price in USD.")
    unit_price: float = Field(description="Discounted final unit price in USD.")
    discount_pct: float = Field(description="Applied discount percentage.")
    discount_cap_pct: float = Field(default=15.0, description="Live merchant autonomy discount cap percentage.")
    shipping_cost: float = Field(default=0.0, description="Corridor shipping fee in USD.")
    total_price: float = Field(description="Final total price including shipping (unit_price * quantity + shipping_cost).")
    projected_margin_pct: float = Field(description="Realized margin percentage satisfying live policy floor.")
    margin_floor_pct: float = Field(default=18.0, description="Live merchant margin floor percentage.")
    gate_evaluation_id: Optional[str] = Field(default=None, description="Deterministic Commitment Gate evaluation ID.")
    status: Literal["OFFER_PRESENTED", "REJECTED_OUT_OF_BOUNDS"] = Field(description="Offer disposition.")
    explanation: str = Field(description="Commercial basis for the offer.")

# ------------------------------------------------------------------------------
# Agent Trust Analyst Schemas
# ------------------------------------------------------------------------------

TrustTier = Literal["ENTERPRISE", "VERIFIED", "PROVISIONAL", "HOSTILE"]

class TrustScreeningFinding(BaseModel):
    """AP2 mandate and cryptographic buyer verification finding."""
    buyer_agent_id: str = Field(description="Identity of incoming buyer agent.")
    trust_tier: TrustTier = Field(description="Resolved trust tier.")
    verdict: Literal["ACCEPT", "CHALLENGE_REQUIRED", "REJECT_UNTRUSTED"] = Field(description="Gateway screening disposition.")
    risk_score: float = Field(ge=0.0, le=1.0, description="Calculated risk score.")
    findings: List[str] = Field(default_factory=list, description="Observed security or cryptographic signals.")
    counter_evidence: Optional[str] = Field(default=None, description="Counter-evidence if hostile replay or velocity breach.")


# ------------------------------------------------------------------------------
# Root Supervisor Unified Structured JSON Output (Frontend & Gate Contract)
# ------------------------------------------------------------------------------

class ProductAttributeItem(BaseModel):
    """Single multimodal enriched attribute with provenance."""
    name: str = Field(description="Attribute name (e.g. fabric_composition, sleeve_length, power_output).")
    value: str = Field(description="Extracted attribute value.")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0, description="Extraction confidence score.")
    provenance: str = Field(default="EXTRACTED_FROM_IMAGE", description="Attribute provenance source.")


class ResolvedProductSummary(BaseModel):
    """Resolved catalog product details from live Firestore products_catalog."""
    sku: str = Field(description="Resolved product SKU.")
    title: str = Field(description="Product display title.")
    vertical_id: str = Field(description="Commerce vertical: apparel, electronics, or grocery_qcommerce.")
    unit_price: float = Field(ge=0.0, description="Live retail unit price in USD.")
    currency: str = Field(default="USD", description="ISO currency code.")
    enriched_attributes: List[ProductAttributeItem] = Field(default_factory=list, description="Structured product attributes.")


class PromiseAgentCard(BaseModel):
    """Individual Promise Engine agent structured output and UI summary."""
    executed: bool = Field(description="Whether promise_agent was invoked during this turn.")
    status: str = Field(description="COMPLETED, SKIPPED, or FAILED.")
    summary: str = Field(description="Concise 1-2 sentence frontend card summary for Promise Engine.")
    result: Optional[CandidatePromiseFinding] = Field(default=None, description="Exact typed CandidatePromiseFinding JSON.")


class CriticAgentCard(BaseModel):
    """Individual Commitment Critic agent structured output and UI summary."""
    executed: bool = Field(description="Whether critic_agent was invoked during this turn.")
    status: str = Field(description="APPROVED, BLOCKED, NEEDS_SUBSTITUTION, or SKIPPED.")
    summary: str = Field(description="Concise 1-2 sentence frontend card summary for Commitment Critic.")
    result: Optional[CritiqueFinding] = Field(default=None, description="Exact typed CritiqueFinding JSON.")


class SubstitutionAgentCard(BaseModel):
    """Individual Substitution Strategist agent structured output and UI summary."""
    executed: bool = Field(description="Whether substitution_agent was invoked during this turn.")
    status: str = Field(description="SUBSTITUTED, NO_SUBSTITUTE, or SKIPPED.")
    summary: str = Field(description="Concise 1-2 sentence frontend card summary for Substitution Strategist.")
    result: Optional[SubstitutionFinding] = Field(default=None, description="Exact typed SubstitutionFinding JSON.")


class NegotiationAgentCard(BaseModel):
    """Individual Negotiation Agent structured output and UI summary."""
    executed: bool = Field(description="Whether negotiation_agent was invoked during this turn.")
    status: str = Field(description="OFFER_PRESENTED, REJECTED_OUT_OF_BOUNDS, or SKIPPED.")
    summary: str = Field(description="Concise 1-2 sentence frontend card summary for Negotiation Agent.")
    result: Optional[NegotiationOfferFinding] = Field(default=None, description="Exact typed NegotiationOfferFinding JSON.")


class AgentResponsesBundle(BaseModel):
    """Per-agent structured responses so the frontend can display each agent card individually."""
    promise_engine: PromiseAgentCard = Field(description="Promise Engine structured card.")
    commitment_critic: CriticAgentCard = Field(description="Commitment Critic structured card.")
    substitution_strategist: SubstitutionAgentCard = Field(description="Substitution Strategist structured card.")
    negotiation_agent: NegotiationAgentCard = Field(description="Negotiation Agent structured card.")


class DeterministicGatePayload(BaseModel):
    """Exact structured numeric contract passed to / verified by the 12/13-Condition Commitment Gate."""
    sku: str = Field(description="Final target SKU (original or recovered substitute).")
    vertical_id: str = Field(description="Vertical profile evaluated: apparel, electronics, or grocery_qcommerce.")
    fulfilment_node_id: str = Field(description="Selected fulfillment node ID.")
    destination_pincode: str = Field(description="Destination postal code.")
    quantity: int = Field(default=1, ge=1, description="Order quantity.")
    base_unit_price: float = Field(ge=0.0, description="Catalog unit price before discount.")
    discounted_unit_price: float = Field(ge=0.0, description="Unit price after applied discount.")
    discount_pct: float = Field(ge=0.0, description="Applied discount percentage.")
    shipping_cost: float = Field(ge=0.0, description="Corridor shipping cost in USD.")
    total_price: float = Field(ge=0.0, description="Total payable order price including shipping.")
    realized_margin_pct: float = Field(description="Net realized margin percentage.")
    margin_floor_pct: float = Field(default=18.0, description="Live merchant policy margin floor.")
    atp_units: int = Field(ge=0, description="Available-to-promise inventory units.")
    cutoff_met: bool = Field(description="True if selected fulfillment node met its carrier dispatch cutoff.")
    gate_evaluation_id: Optional[str] = Field(default=None, description="Deterministic Commitment Gate evaluation ID.")
    gate_passed: bool = Field(description="True only when all deterministic core + vertical conditions passed.")
    conditions_evaluated: int = Field(default=12, ge=0, description="Total deterministic conditions evaluated.")
    failed_condition_ids: List[str] = Field(default_factory=list, description="Exact IDs of any failed gate conditions.")


class LedgerCommitResult(BaseModel):
    """BigQuery SHA-256 hash-chained ledger confirmation (populated when order is committed)."""
    commitment_id: str = Field(description="Commitment block ID.")
    sequence_num: int = Field(description="Monotonic chain sequence number.")
    current_hash: str = Field(description="SHA-256 hash of this commitment block.")
    table: str = Field(description="BigQuery destination table.")


class AgentTimelineStep(BaseModel):
    """Ordered execution trace step for frontend visualization."""
    step: int = Field(ge=1, description="1-based execution order.")
    agent: str = Field(description="Agent name (catalog_search, promise_agent, critic_agent, substitution_agent, negotiation_agent).")
    status: str = Field(description="COMPLETED, APPROVED, BLOCKED, SUBSTITUTED, SKIPPED, OFFER_PRESENTED, or COMMITTED.")
    summary: str = Field(description="1-sentence description of what this agent verified or decided.")


class TransactionOrchestrationOutput(BaseModel):
    """Strict structured JSON contract returned by vitrine_commerce_supervisor for Frontend & Commitment Gate."""
    txn_id: str = Field(description="Unique transaction or interaction identifier.")
    intent: Literal["FULL_TRANSACTION", "CATALOG_SEARCH", "INVENTORY_CHECK", "NEGOTIATION", "COMMIT_ORDER", "GREETING"] = Field(
        description="Classified user request intent."
    )
    status: Literal[
        "OFFER_PRESENTED",
        "SUBSTITUTION_OFFER_PRESENTED",
        "BLOCKED",
        "REJECTED_OUT_OF_BOUNDS",
        "COMMITTED",
        "INFO",
    ] = Field(description="Final transaction disposition.")
    product: Optional[ResolvedProductSummary] = Field(default=None, description="Resolved primary or substituted product.")
    catalog_matches: List[ResolvedProductSummary] = Field(
        default_factory=list, description="Populated for catalog browse/search queries."
    )
    agents: AgentResponsesBundle = Field(description="Individual structured JSON responses and summaries for every sub-agent.")
    gate_payload: Optional[DeterministicGatePayload] = Field(
        default=None, description="Exact numeric contract verified by the 12/13-Condition Commitment Gate."
    )
    ledger_commit: Optional[LedgerCommitResult] = Field(
        default=None, description="BigQuery SHA-256 ledger block details when an order is committed."
    )
    agent_timeline: List[AgentTimelineStep] = Field(
        default_factory=list, description="Ordered multi-agent execution timeline for UI step rendering."
    )
    executive_summary: str = Field(description="Concise human-readable summary of the full evaluation.")
    next_action_prompt: str = Field(description="Suggested follow-up action for the user or buyer agent.")
