"""Live Smoke Test for ADK Web Server (`http://127.0.0.1:8000`) + strict JSON TransactionOrchestrationOutput."""

from __future__ import annotations

import json
import sys
import time
import httpx

ADK_BASE = "http://127.0.0.1:8000"


def main() -> None:
    from vitrine_agents.schemas import TransactionOrchestrationOutput

    with httpx.Client(timeout=180.0) as client:
        # 1. Wait until ADK Web is listening & verify discovered apps
        r = None
        for _ in range(30):
            try:
                r = client.get(f"{ADK_BASE}/list-apps")
                if r.status_code == 200:
                    break
            except Exception:
                pass
            time.sleep(1.0)
        assert r is not None and r.status_code == 200, "ADK Web Server did not become ready on :8000"
        apps = r.json()
        print(f"[ADK Web] Discovered apps: {apps}")
        assert "transaction" in apps, f"'transaction' not found in {apps}"

        # 2. Create session
        sess = client.post(
            f"{ADK_BASE}/apps/transaction/users/demo-tester/sessions",
            json={},
        )
        sess.raise_for_status()
        session_id = sess.json()["id"]
        print(f"[ADK Web] Created session: {session_id}")

        # 3. Send exact full transaction prompt & validate strict Pydantic JSON output
        prompt = "Evaluate full transaction for SKU-4829-SILK-BLOUSE to pincode 98101"
        print(f"[ADK Web] Sending prompt: {prompt}")
        run_resp = client.post(
            f"{ADK_BASE}/run",
            json={
                "app_name": "transaction",
                "user_id": "demo-tester",
                "session_id": session_id,
                "new_message": {
                    "role": "user",
                    "parts": [{"text": prompt}],
                },
            },
        )
        run_resp.raise_for_status()
        events = run_resp.json()
        tool_calls = []
        final_texts = []
        for ev in events:
            content = ev.get("content") or {}
            for part in content.get("parts") or []:
                if "functionCall" in part:
                    tool_calls.append(part["functionCall"]["name"])
                if "text" in part and part["text"].strip():
                    final_texts.append((ev.get("author", ""), part["text"].strip()))

        print(f"[ADK Web] Tool calls executed autonomously: {tool_calls}")
        assert final_texts, "No text output from ADK Web!"
        author, raw_final = final_texts[-1]
        print(f"[ADK Web] Final output author: {author}")

        # Validate strictly against Pydantic TransactionOrchestrationOutput
        parsed = TransactionOrchestrationOutput.model_validate_json(raw_final)
        print("\n[ADK Web] Validated Structured JSON Output:")
        print(json.dumps(parsed.model_dump(), indent=2))

        assert parsed.intent == "FULL_TRANSACTION"
        assert parsed.agents.promise_engine.executed is True
        assert parsed.agents.commitment_critic.executed is True
        assert parsed.agents.negotiation_agent.executed is True
        assert parsed.gate_payload is not None
        assert parsed.gate_payload.total_price == round(
            parsed.gate_payload.discounted_unit_price * parsed.gate_payload.quantity + parsed.gate_payload.shipping_cost,
            2,
        ), f"Total price mismatch: {parsed.gate_payload}"
        assert len(parsed.agent_timeline) >= 3
        print("\n[OK] STRICT STRUCTURED JSON MULTI-AGENT + GATE PAYLOAD TEST PASSED!")


if __name__ == "__main__":
    main()
