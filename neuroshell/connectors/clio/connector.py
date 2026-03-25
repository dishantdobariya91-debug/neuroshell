"""Clio legal practice management connector."""
from __future__ import annotations
from typing import Any, Dict
from neuroshell.connectors.base import BaseConnector, ConnectorContext, ConnectorResult
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class ClioConnector(BaseConnector):
    name              = "clio"
    display_name      = "Clio Legal"
    requires_oauth    = True
    BASE_URL          = "https://app.clio.com/api/v4"
    supported_actions = [
        "clio_create_task", "clio_list_matters", "clio_create_note",
        "clio_upload_document", "clio_update_matter", "clio_create_contact",
        "clio_list_tasks", "clio_get_matter",
    ]

    async def authenticate(self, ctx: ConnectorContext) -> ConnectorContext:
        token = ctx.config.get("clio_access_token") or ctx.access_token
        ctx.access_token = token
        return ctx

    async def validate_permissions(self, action: str, ctx: ConnectorContext) -> bool:
        return bool(ctx.access_token)

    async def dry_run(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        return self._ok(action, {"dry_run": True, "action": action,
                                  "message": f"Would execute {action} in Clio"})

    async def execute(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        ctx = await self.authenticate(ctx)
        if not ctx.access_token:
            return self._err(action, "Clio not connected. Add CLIO_ACCESS_TOKEN to .env")
        try:
            import httpx
            headers = {"Authorization": f"Bearer {ctx.access_token}",
                       "Content-Type": "application/json"}
            async with httpx.AsyncClient(timeout=15) as client:
                if action == "clio_create_task":
                    resp = await client.post(
                        f"{self.BASE_URL}/tasks.json",
                        headers=headers,
                        json={"data": {"name": args.get("name", "New Task"),
                                       "due_at": args.get("due_at", ""),
                                       "description": args.get("description", "")}})
                    resp.raise_for_status()
                    return self._ok(action, resp.json(), evidence={"task_id": resp.json().get("data", {}).get("id")})
                elif action == "clio_list_matters":
                    resp = await client.get(f"{self.BASE_URL}/matters.json", headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
                    return self._ok(action, {"matters": data.get("data", []),
                                              "count": len(data.get("data", []))})
                elif action == "clio_create_note":
                    resp = await client.post(
                        f"{self.BASE_URL}/notes.json", headers=headers,
                        json={"data": {"subject": args.get("subject", "Note"),
                                       "detail":  args.get("detail", args.get("body", ""))}})
                    resp.raise_for_status()
                    return self._ok(action, resp.json())
                return self._err(action, f"Action not implemented: {action}")
        except Exception as e:
            return self._err(action, f"Clio error: {e}")

    async def verify(self, result: ConnectorResult, ctx: ConnectorContext) -> ConnectorResult:
        return result
