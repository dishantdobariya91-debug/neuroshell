"""Salesforce CRM connector."""
from __future__ import annotations
from typing import Any, Dict
from neuroshell.connectors.base import BaseConnector, ConnectorContext, ConnectorResult
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class SalesforceConnector(BaseConnector):
    name              = "salesforce"
    display_name      = "Salesforce"
    requires_oauth    = True
    supported_actions = [
        "sf_create_lead", "sf_create_task", "sf_list_opportunities",
        "sf_update_record", "sf_query", "sf_create_contact",
    ]

    async def authenticate(self, ctx: ConnectorContext) -> ConnectorContext:
        ctx.access_token = ctx.config.get("sf_access_token", "")
        ctx.config.setdefault("instance_url", ctx.config.get("sf_instance_url", ""))
        return ctx

    async def validate_permissions(self, action: str, ctx: ConnectorContext) -> bool:
        return bool(ctx.access_token)

    async def dry_run(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        return self._ok(action, {"dry_run": True, "action": action,
                                  "message": f"Would execute {action} in Salesforce"})

    async def execute(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        ctx = await self.authenticate(ctx)
        if not ctx.access_token:
            return self._err(action, "Salesforce not configured. Add SF_ACCESS_TOKEN to .env")
        base = ctx.config.get("instance_url", "")
        try:
            import httpx
            headers = {"Authorization": f"Bearer {ctx.access_token}",
                       "Content-Type": "application/json"}
            async with httpx.AsyncClient(timeout=15) as client:
                if action == "sf_create_lead":
                    resp = await client.post(
                        f"{base}/services/data/v57.0/sobjects/Lead/",
                        headers=headers,
                        json={"FirstName": args.get("first_name", ""),
                              "LastName":  args.get("last_name", "New"),
                              "Company":   args.get("company", "Unknown"),
                              "Email":     args.get("email", "")})
                    resp.raise_for_status()
                    return self._ok(action, resp.json(),
                                    evidence={"lead_id": resp.json().get("id")})
                elif action == "sf_query":
                    soql = args.get("soql", args.get("query", "SELECT Id,Name FROM Contact LIMIT 10"))
                    resp = await client.get(
                        f"{base}/services/data/v57.0/query/",
                        headers=headers, params={"q": soql})
                    resp.raise_for_status()
                    data = resp.json()
                    return self._ok(action, {"records": data.get("records", []),
                                              "count": data.get("totalSize", 0)})
                return self._err(action, f"Not implemented: {action}")
        except Exception as e:
            return self._err(action, f"Salesforce error: {e}")

    async def verify(self, result: ConnectorResult, ctx: ConnectorContext) -> ConnectorResult:
        return result
