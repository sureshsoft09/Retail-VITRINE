"""ATP (Available To Promise) deterministic calculator.

Pure Python function: on_hand - reserved - safety_stock.
Emits an auditable computation_id so no inventory quantity is ever LLM-authored.
"""

from typing import Dict, Any
from uuid import uuid4


def calculate_atp(on_hand: int, reserved: int, safety_stock: int, requested_quantity: int) -> Dict[str, Any]:
    """Calculates available units and returns binary availability with computation_id."""
    available = max(0, int(on_hand) - int(reserved) - int(safety_stock))
    is_satisfiable = available >= int(requested_quantity)

    return {
        "computation_id": f"calc-atp-{uuid4().hex[:10]}",
        "on_hand": int(on_hand),
        "reserved": int(reserved),
        "safety_stock": int(safety_stock),
        "available_units": available,
        "requested_quantity": int(requested_quantity),
        "is_satisfiable": is_satisfiable,
    }
