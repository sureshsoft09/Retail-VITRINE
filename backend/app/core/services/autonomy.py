"""Autonomy Policy Service backed by Firestore (hot control plane) + BigQuery audit history.

Controls autonomous commercial authority parameters, active vertical profile,
Fit Assurance threshold, and the instant emergency kill switch.
"""

from typing import Dict, Any, Optional
from pydantic import BaseModel

from backend.app.gcp.store import vitrine_store


class AutonomyPolicy(BaseModel):
    merchant_id: str = "merchant_vitrine_default"
    merchant_name: str = "VITRINE Autonomous Commerce"
    active_vertical: str = "apparel"
    max_discount_pct: float = 15.0
    margin_floor_pct: float = 18.0
    max_order_usd: float = 250.0
    min_fit_confidence: float = 0.65
    return_handling_cost_usd: float = 14.0
    buyer_reputation_floor: float = 0.40
    kill_switch_active: bool = False
    replay_mode_active: bool = False
    updated_by: str = "system"
    updated_at: Optional[str] = None


class AutonomyManager:
    """Firestore + BigQuery backed commercial policy manager."""

    def get_policy(self, merchant_id: str = "merchant_vitrine_default") -> AutonomyPolicy:
        raw = vitrine_store.get_merchant_config(merchant_id)
        return AutonomyPolicy(**{k: v for k, v in raw.items() if k in AutonomyPolicy.model_fields})

    def update_policy(
        self, updates: Dict[str, Any], merchant_id: str = "merchant_vitrine_default", updated_by: str = "operator"
    ) -> AutonomyPolicy:
        updated = vitrine_store.update_merchant_config(updates, merchant_id=merchant_id, updated_by=updated_by)
        return AutonomyPolicy(**{k: v for k, v in updated.items() if k in AutonomyPolicy.model_fields})

    def toggle_kill_switch(self, active: bool, merchant_id: str = "merchant_vitrine_default") -> bool:
        updated = vitrine_store.update_merchant_config(
            {"kill_switch_active": bool(active)}, merchant_id=merchant_id, updated_by="kill_switch_action"
        )
        return bool(updated.get("kill_switch_active", False))


# Singleton instance
autonomy_manager = AutonomyManager()
