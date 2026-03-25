"""RingCentral connector — SMS, calls, messaging."""
from __future__ import annotations
from typing import Any, Dict
from neuroshell.connectors.base import BaseConnector, ConnectorContext, ConnectorResult
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class RingCentralConnector(BaseConnector):
    name              = "ringcentral"
    display_name      = "RingCentral"
    requires_oauth    = True
    BASE_URL          = "https://platform.ringcentral.com/restapi/v1.0"
    supported_actions = [
        "ringcentral_send_sms", "ringcentral_make_call",
        "ringcentral_send_fax", "ringcentral_list_messages",
    ]

    async def authenticate(self, ctx: ConnectorContext) -> ConnectorContext:
        ctx.access_token = ctx.config.get("ringcentral_access_token", "")
        return ctx

    async def validate_permissions(self, action: str, ctx: ConnectorContext) -> bool:
        return bool(ctx.access_token)

    async def dry_run(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        return self._ok(action, {"dry_run": True, "action": action,
                                  "message": f"Would execute {action} via RingCentral"})

    async def execute(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        ctx = await self.authenticate(ctx)
        if not ctx.access_token:
            return self._err(action, "RingCentral not configured. Add RINGCENTRAL_ACCESS_TOKEN to .env")
        try:
            import httpx
            headers = {"Authorization": f"Bearer {ctx.access_token}",
                       "Content-Type": "application/json"}
            async with httpx.AsyncClient(timeout=15) as client:
                if action == "ringcentral_send_sms":
                    resp = await client.post(
                        f"{self.BASE_URL}/account/~/extension/~/sms",
                        headers=headers,
                        json={"from": {"phoneNumber": args.get("from", "")},
                              "to":   [{"phoneNumber": args.get("to", "")}],
                              "text": args.get("message", args.get("text", ""))})
                    resp.raise_for_status()
                    return self._ok(action, resp.json(),
                                    evidence={"message_id": resp.json().get("id")})
                return self._err(action, f"Not implemented: {action}")
        except Exception as e:
            return self._err(action, f"RingCentral error: {e}")

    async def verify(self, result: ConnectorResult, ctx: ConnectorContext) -> ConnectorResult:
        return result
