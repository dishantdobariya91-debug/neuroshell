"""Microsoft 365 connector — email, calendar, Teams via Graph API."""
from __future__ import annotations
from typing import Any, Dict
from neuroshell.connectors.base import BaseConnector, ConnectorContext, ConnectorResult
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class MicrosoftConnector(BaseConnector):
    name             = "microsoft"
    display_name     = "Microsoft 365"
    requires_oauth   = True
    supported_actions = [
        "send_email", "send_outlook_email",
        "create_calendar_event", "list_calendar_events",
        "send_teams_message", "upload_onedrive_file",
        "create_sharepoint_document",
    ]

    async def authenticate(self, ctx: ConnectorContext) -> ConnectorContext:
        if not ctx.access_token and ctx.user_id:
            try:
                from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
                token = await MicrosoftTokenStore().get_access_token(ctx.user_id)
                ctx.access_token = token or ""
            except Exception as e:
                logger.warning("ms_auth_failed", error=str(e))
        return ctx

    async def validate_permissions(self, action: str, ctx: ConnectorContext) -> bool:
        return bool(ctx.access_token)

    async def dry_run(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        return self._ok(action, {
            "dry_run": True, "action": action,
            "connector": self.name, "args_preview": args,
            "message": f"Would execute {action} via Microsoft Graph API",
        })

    async def execute(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        ctx = await self.authenticate(ctx)
        if not ctx.access_token:
            return self._err(action, "Microsoft not connected. Run: neuro auth microsoft")
        try:
            if action in ("send_email", "send_outlook_email"):
                return await self._send_email(args, ctx)
            elif action == "create_calendar_event":
                return await self._create_event(args, ctx)
            elif action == "list_calendar_events":
                return await self._list_events(args, ctx)
            elif action == "send_teams_message":
                return await self._send_teams(args, ctx)
            return self._err(action, f"Unknown action: {action}")
        except Exception as e:
            return self._err(action, str(e))

    async def verify(self, result: ConnectorResult, ctx: ConnectorContext) -> ConnectorResult:
        if result.success:
            result.evidence["verified_at"] = str(__import__('datetime').datetime.utcnow())
            result.evidence["connector"]   = self.name
        return result

    @property
    def _retry_attempts(self): return 2

    async def _send_email(self, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        from neuroshell.services.microsoft_service import MicrosoftService
        ok = await MicrosoftService().send_email(
            ctx.access_token,
            to      = args.get("to", args.get("recipient", "")),
            subject = args.get("subject", "(no subject)"),
            body    = args.get("body", args.get("message", "")),
        )
        return self._ok("send_email", {"sent": ok, "via": "microsoft_graph"},
                        evidence={"method": "graph_sendMail"})

    async def _create_event(self, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        from neuroshell.services.microsoft_service import MicrosoftService
        event = await MicrosoftService().create_calendar_event(
            ctx.access_token,
            subject   = args.get("subject", "New Event"),
            start_iso = args.get("start_iso", args.get("start", "")),
            end_iso   = args.get("end_iso",   args.get("end", "")),
            body      = args.get("body", ""),
            attendees = args.get("attendees", []),
        )
        return self._ok("create_calendar_event", event,
                        evidence={"event_id": event.get("id", "")})

    async def _list_events(self, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        from neuroshell.services.microsoft_service import MicrosoftService
        events = await MicrosoftService().list_calendar_events(ctx.access_token, top=10)
        return self._ok("list_calendar_events", {"events": events, "count": len(events)})

    async def _send_teams(self, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        from neuroshell.services.microsoft_service import MicrosoftService
        result = await MicrosoftService().send_teams_message(
            ctx.access_token,
            team_id    = args.get("team_id", ""),
            channel_id = args.get("channel_id", ""),
            message    = args.get("message", args.get("body", "")),
        )
        return self._ok("send_teams_message", result)
