"""Real UCP 2026-08-25 Client for Buyer Agents, Shopper UI, and Headless Agent-to-Agent Flows.

Discovers merchants via `GET /.well-known/ucp`, validates against `BusinessSchema`,
and calls the merchant's MCP tools via JSON-RPC 2.0 with `UCP-Agent` headers and
idempotency keys.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

import httpx
from ucp_sdk.models.schemas import ProfileBusinessSchema

DEFAULT_PLATFORM_PROFILE = "https://vitrine-shopper-agent.example/.well-known/ucp"


class UCPClient:
    """Standard UCP 2026-08-25 client speaking MCP JSON-RPC 2.0."""

    def __init__(self, platform_keys: List[Dict[str, Any]], platform_profile: str = DEFAULT_PLATFORM_PROFILE):
        self.client = httpx.AsyncClient(timeout=30.0)
        self.platform_keys = platform_keys
        self.platform_profile = platform_profile
        self.merchants: Dict[str, Dict[str, Any]] = {}

    async def discover(self, merchant_url: str) -> Dict[str, Any]:
        """Fetches and strictly validates a merchant's /.well-known/ucp profile via ProfileBusinessSchema."""
        base = merchant_url.rstrip("/")
        resp = await self.client.get(f"{base}/.well-known/ucp")
        resp.raise_for_status()
        raw_profile = resp.json()
        profile = ProfileBusinessSchema.model_validate(raw_profile)
        ucp = profile.ucp

        shopping_services = ucp.services.get("dev.ucp.shopping", [])
        mcp_service = next((s for s in shopping_services if getattr(s, "transport", None) == "mcp"), shopping_services[0])
        transports = [getattr(s, "transport", "unknown") for s in shopping_services]

        info = {
            "url": base,
            "name": base.split("//")[-1],
            "ucp_version": ucp.version,
            "mcp_endpoint": str(mcp_service.endpoint),
            "transports": transports,
            "capabilities": list((ucp.capabilities or {}).keys()),
            "payment_handlers": [
                h.id for handlers in (ucp.payment_handlers or {}).values() for h in handlers
            ],
            "keys": [k.model_dump(exclude_none=True) for k in (profile.keys or [])],
            "raw_profile": raw_profile,
        }
        self.merchants[base] = info
        return info

    async def mcp_call(
        self,
        merchant_url: str,
        tool_name: str,
        arguments: Dict[str, Any],
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Calls a merchant's UCP MCP tool via JSON-RPC 2.0 with RFC 8941 UCP-Agent header."""
        base = merchant_url.rstrip("/")
        if base not in self.merchants:
            await self.discover(base)
        merchant = self.merchants[base]
        meta = {
            "ucp-agent": {
                "profile": self.platform_profile,
                "keys": self.platform_keys,
            },
            "idempotency-key": idempotency_key or str(uuid.uuid4()),
        }
        resp = await self.client.post(
            merchant["mcp_endpoint"],
            headers={"UCP-Agent": f'profile="{self.platform_profile}"'},
            json={
                "jsonrpc": "2.0",
                "id": uuid.uuid4().hex,
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": {"meta": meta, **arguments},
                },
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"UCP MCP error ({tool_name}): {data['error']}")
        return data["result"]["structuredContent"]

    async def close(self) -> None:
        await self.client.aclose()
