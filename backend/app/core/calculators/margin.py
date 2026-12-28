"""Margin, Landed Cost & Fit-Assurance Return-Risk deterministic calculator.

Enforces minimum margin floors set by commercial policy and dynamically prices
expected return risk when apparel fit confidence is uncertain (ENHANCEMENTS §3.1).
"""

from typing import Dict, Any, Optional
from uuid import uuid4


def calculate_margin(
    unit_price: float,
    landed_cost: float,
    fulfilment_cost: float,
    shipping_cost: float,
    margin_floor_pct: float = 18.0,
    fit_confidence: Optional[float] = None,
    return_handling_cost: float = 14.0,
    vertical_id: str = "apparel",
) -> Dict[str, Any]:
    """Calculates realized net margin and return-risk-adjusted policy floor."""
    expected_return_risk_cost = 0.0
    effective_margin_floor_pct = float(margin_floor_pct)

    # Fit Assurance return-risk pricing for Apparel:
    # Lower fit confidence increases expected reverse-logistics exposure and raises the margin floor.
    if vertical_id == "apparel" and fit_confidence is not None:
        clamped_fit = max(0.0, min(1.0, float(fit_confidence)))
        return_probability = max(0.0, 1.0 - clamped_fit)
        expected_return_risk_cost = round(return_probability * float(return_handling_cost), 2)
        if clamped_fit < 0.85:
            # Dynamically raise margin floor up to +6% for low/medium fit confidence
            floor_surcharge_pct = round((0.85 - clamped_fit) * 15.0, 2)
            effective_margin_floor_pct = round(float(margin_floor_pct) + floor_surcharge_pct, 2)

    total_cost = float(landed_cost) + float(fulfilment_cost) + float(shipping_cost) + expected_return_risk_cost
    net_margin = float(unit_price) - total_cost
    margin_pct = (net_margin / float(unit_price)) * 100.0 if float(unit_price) > 0 else 0.0

    violates_floor = margin_pct < effective_margin_floor_pct

    return {
        "computation_id": f"calc-margin-{uuid4().hex[:10]}",
        "unit_price": round(float(unit_price), 2),
        "total_cost": round(total_cost, 2),
        "expected_return_risk_cost": expected_return_risk_cost,
        "net_margin": round(net_margin, 2),
        "margin_pct": round(margin_pct, 2),
        "base_margin_floor_pct": round(float(margin_floor_pct), 2),
        "margin_floor_pct": effective_margin_floor_pct,
        "violates_floor": violates_floor,
    }
