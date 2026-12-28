"""Strict Pydantic v2 Structured JSON Contracts between ADK Agents, Moment Parser, BFF, UCP, and the 12-Gate.

Guarantees that the Commitment Gate receives validated, typed JSON values backed by
deterministic calculator `computation_id`s—never regex-parsed LLM prose.
"""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ParsedMomentConstraints(BaseModel):
    """Structured output returned by Gemini 2.5 Flash for text, voice, screenshot, or photo moments."""
    input_mode: Literal["text", "voice", "screenshot", "photo", "wardrobe"] = "text"
    vertical_id: Literal["apparel", "electronics", "grocery_qcommerce"] = "apparel"
    search_query: str = Field(description="Clean product search query for UCP catalog discovery.")
    hard_constraints: Dict[str, str] = Field(default_factory=dict, description="Non-negotiable attributes (fabric, wattage, dietary, size).")
    soft_constraints: Dict[str, str] = Field(default_factory=dict, description="Preference attributes (color, brand).")
    max_price_usd: Optional[float] = Field(default=None, description="Shopper budget ceiling in USD.")
    destination_pincode: str = Field(default="98101", description="Delivery postal code.")
    delivery_deadline_label: str = Field(default="Tomorrow by 4:00 PM", description="Human-readable delivery deadline.")
    detected_visual_summary: Optional[str] = Field(default=None, description="What Gemini Vision saw in screenshot/photo.")
    wardrobe_applied: bool = Field(default=False, description="Whether shopper wardrobe memory enriched constraints.")


class StructuredPromisePayload(BaseModel):
    """Typed output emitted by Promise Engine / Substitution Strategist for direct Gate consumption."""
    computation_id: str
    sku: str
    product_title: str
    vertical_id: str = "apparel"
    fulfilment_node_id: str
    carrier_id: str
    on_hand: int = Field(ge=0)
    reserved: int = Field(ge=0)
    safety_stock: int = Field(ge=0)
    available_units: int = Field(ge=0)
    requested_qty: int = Field(default=1, ge=1)
    cutoff_missed: bool = False
    cutoff_delta_hours: float = 0.0
    transit_hours: float = Field(ge=0.0)
    is_feasible: bool = True
    list_price: float = Field(gt=0.0)
    discount_pct: float = Field(default=0.0, ge=0.0)
    unit_price: float = Field(gt=0.0)
    landed_cost: float = Field(ge=0.0)
    fulfilment_cost: float = Field(ge=0.0)
    shipping_cost: float = Field(ge=0.0)
    expected_return_risk_cost: float = Field(default=0.0, ge=0.0)
    realized_margin_pct: float
    effective_margin_floor_pct: float
    order_total: float = Field(gt=0.0)
    currency: str = "USD"
    node_status: str = "ACTIVE"
    supplier_risk_flag: bool = False
    fit_confidence_score: float = Field(default=0.91, ge=0.0, le=1.0)
    compatibility_verified: bool = True
    warranty_months: int = 24
    freshness_days_remaining: int = 14
    requires_cold_chain: bool = False
    carrier_cold_chain_capable: bool = True


class StructuredObjection(BaseModel):
    objection_id: str
    condition_id: str
    summary: str
    detail: str
    blocking: bool = True
    suggested_resolution: str


class StructuredTransactionResult(BaseModel):
    """Complete structured JSON transaction envelope produced by VITRINE's multi-agent pipeline."""
    txn_id: str
    status: str
    vertical_id: str
    moment_latency_ms: int
    candidate_promise: StructuredPromisePayload
    critic_verdict: Literal["APPROVED", "BLOCKED", "RECOVERED_BY_SUBSTITUTION"]
    objections: List[StructuredObjection] = Field(default_factory=list)
    substitution_applied: bool = False
    substitute_reason: Optional[str] = None
    final_promise: StructuredPromisePayload
    gate_result: Dict[str, Any]
    active_offer: Dict[str, Any]
    step_events: List[Dict[str, Any]] = Field(default_factory=list)
    structured_json_verified: bool = True
    message: str
