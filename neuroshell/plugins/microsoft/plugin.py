"""Microsoft ecosystem plugin — Outlook, Calendar, Teams."""

from __future__ import annotations

from typing import Any, Dict

from neuroshell.plugins.base import BasePlugin, PluginManifest


class Plugin(BasePlugin):
    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="microsoft",
            version="0.1.0",
            description="Microsoft 365 integration — Outlook, Calendar, Teams",
            platforms=["windows", "linux", "macos"],
            commands=["outlook.send", "calendar.create", "calendar.list", "teams.message"],
            permissions=["network", "oauth"],
            requires_auth=True,
        )

    def is_available(self) -> bool:
        from neuroshell.core.config import get_settings
        s = get_settings()
        return bool(s.microsoft_client_id and s.microsoft_client_secret)

    def handle(self, command: str, args: Dict[str, Any]) -> Any:
        import asyncio
        handlers = {
            "outlook.send":     self._send_email,
            "calendar.create":  self._create_event,
            "calendar.list":    self._list_events,
            "teams.message":    self._send_teams,
        }
        fn = handlers.get(command)
        if fn is None:
            raise ValueError(f"Unknown Microsoft command: {command}")
        return asyncio.run(fn(args))

    async def _send_email(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = args.get("access_token", "")
        from neuroshell.services.microsoft_service import MicrosoftService
        ok = await MicrosoftService().send_email(
            token,
            to=args["to"],
            subject=args.get("subject", "(no subject)"),
            body=args.get("body", ""),
        )
        return {"sent": ok}

    async def _create_event(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = args.get("access_token", "")
        from neuroshell.services.microsoft_service import MicrosoftService
        return await MicrosoftService().create_calendar_event(
            token,
            subject=args["subject"],
            start_iso=args["start_iso"],
            end_iso=args["end_iso"],
            body=args.get("body", ""),
            attendees=args.get("attendees", []),
        )

    async def _list_events(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = args.get("access_token", "")
        from neuroshell.services.microsoft_service import MicrosoftService
        events = await MicrosoftService().list_calendar_events(token, top=args.get("top", 10))
        return {"events": events}

    async def _send_teams(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = args.get("access_token", "")
        from neuroshell.services.microsoft_service import MicrosoftService
        return await MicrosoftService().send_teams_message(
            token,
            team_id=args["team_id"],
            channel_id=args["channel_id"],
            message=args["message"],
        )
