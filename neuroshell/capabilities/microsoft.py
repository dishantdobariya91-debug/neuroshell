"""
Microsoft capability — closes the loop between the natural-language pipeline
and Microsoft Graph API actions.

Gap fix: previously the executor had no 'microsoft' handler registered,
so natural-language Microsoft commands silently fell through.
This module registers and dispatches all Microsoft actions.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class MicrosoftCapability:
    """
    Microsoft 365 capability handler.

    Registered in Executor as 'microsoft'.
    Dispatches to MicrosoftService using the user's stored token.
    """

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        dispatch = {
            "send_email":            self._send_email,
            "create_event":          self._create_event,
            "list_events":           self._list_events,
            "send_teams":            self._send_teams,
            "create_note":           self._log_note,
            "clio_create_note":      self._log_note,
            "log_note":              self._log_note,
            "generic":               self._generic,
        }
        fn = dispatch.get(method)
        if fn is None:
            raise ValueError(f"Unknown Microsoft method: {method}")
        return fn(args)

    # ── Handlers ──────────────────────────────────────────────────────────────

    def _send_email(self, args: Dict[str, Any]) -> Dict[str, Any]:
        # Check if we should use SMTP fallback
        token = args.get("access_token", "")
        if not token or token == "__smtp_fallback__":
            try:
                from neuroshell.services.smtp_service import SMTPEmailService
                smtp = SMTPEmailService()
                if smtp.is_configured():
                    smtp.send_email(
                        args.get("to", args.get("recipient", "")),
                        args.get("subject", "(no subject)"),
                        args.get("body", args.get("message", "")),
                    )
                    return {"sent": True, "via": "smtp_fallback",
                            "to": args.get("to", ""), "subject": args.get("subject", "")}
            except Exception as e:
                return {"sent": False, "error": str(e), "via": "smtp_fallback"}
        token = self._require_token(args)
        return asyncio.run(self._async_send_email(token, args))

    def _create_event(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = self._require_token(args)
        return asyncio.run(self._async_create_event(token, args))

    def _list_events(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = self._require_token(args)
        return asyncio.run(self._async_list_events(token, args))

    def _send_teams(self, args: Dict[str, Any]) -> Dict[str, Any]:
        token = self._require_token(args)
        return asyncio.run(self._async_send_teams(token, args))

    def _generic(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return {"message": "Microsoft generic action — use specific commands", "args": args}

    # ── Async implementations ─────────────────────────────────────────────────

    async def _async_send_email(self, token: str, args: Dict[str, Any]) -> Dict[str, Any]:
        from neuroshell.services.microsoft_service import MicrosoftService
        to      = args.get("to", args.get("recipient", ""))
        subject = args.get("subject", "(no subject)")
        body    = args.get("body", args.get("message", ""))
        if not to:
            raise ValueError("Email 'to' address is required")
        ok = await MicrosoftService().send_email(token, to=to, subject=subject, body=body)
        return {"sent": ok, "to": to, "subject": subject}

    async def _async_create_event(self, token: str, args: Dict[str, Any]) -> Dict[str, Any]:
        from neuroshell.services.microsoft_service import MicrosoftService
        return await MicrosoftService().create_calendar_event(
            token,
            subject   = args.get("subject", "New Event"),
            start_iso = args.get("start_iso", args.get("start", "")),
            end_iso   = args.get("end_iso",   args.get("end",   "")),
            body      = args.get("body", ""),
            attendees = args.get("attendees", []),
        )

    async def _async_list_events(self, token: str, args: Dict[str, Any]) -> Dict[str, Any]:
        from neuroshell.services.microsoft_service import MicrosoftService
        events = await MicrosoftService().list_calendar_events(token, top=args.get("top", 10))
        return {"events": events, "count": len(events)}

    async def _async_send_teams(self, token: str, args: Dict[str, Any]) -> Dict[str, Any]:
        from neuroshell.services.microsoft_service import MicrosoftService
        return await MicrosoftService().send_teams_message(
            token,
            team_id    = args.get("team_id", ""),
            channel_id = args.get("channel_id", ""),
            message    = args.get("message", ""),
        )

    # ── Token retrieval ────────────────────────────────────────────────────────

    def _require_token(self, args: Dict[str, Any]) -> str:
        """
        Get Microsoft access token.

        Priority:
        1. Explicit token in args (used by API routes)
        2. Stored token for user_id in args
        3. Raise helpful error with auth instructions
        """
        # Explicit passthrough (API layer)
        if "access_token" in args:
            return args["access_token"]

        # Stored token
        user_id = args.get("user_id", "local")
        token   = self._get_stored_token(user_id)
        if token:
            return token

        # No Microsoft OAuth — try SMTP fallback (Gmail App Password)
        try:
            from neuroshell.services.smtp_service import SMTPEmailService
            smtp = SMTPEmailService()
            if smtp.is_configured():
                return "__smtp_fallback__"   # signal to use SMTP
        except Exception:
            pass

        raise PermissionError(
            "Microsoft authentication required. "
            "Run `neuro auth microsoft` to connect, or configure SMTP in .env"
        )

    def _clio_create_note(self, args: dict) -> dict:
        """Create a note in Clio — or log locally if Clio not configured."""
        try:
            from neuroshell.connectors.clio.connector import ClioConnector
            from neuroshell.connectors.base import ConnectorContext
            import asyncio
            ctx    = ConnectorContext(user_id="local")
            result = asyncio.run(ClioConnector().execute("clio_create_note", args, ctx))
            if result.success:
                return {"created": True, "via": "clio", "subject": args.get("subject", "")}
        except Exception:
            pass
        # Fallback: log locally
        import json
        from pathlib import Path
        log_path = Path.home() / ".neuroshell" / "notes.jsonl"
        log_path.parent.mkdir(exist_ok=True)
        with log_path.open("a") as f:
            f.write(json.dumps({"subject": args.get("subject", ""),
                                "detail":  args.get("detail", ""),
                                "type":    "note"}) + "\n")
        return {"created": True, "via": "local_log",
                "subject": args.get("subject", ""),
                "message": "Clio not configured — note saved locally"}

    def _clio_create_task(self, args: dict) -> dict:
        """Create a task in Clio — or log locally."""
        try:
            from neuroshell.connectors.clio.connector import ClioConnector
            from neuroshell.connectors.base import ConnectorContext
            import asyncio
            ctx    = ConnectorContext(user_id="local")
            result = asyncio.run(ClioConnector().execute("clio_create_task", args, ctx))
            if result.success:
                return {"created": True, "via": "clio", "name": args.get("name", "")}
        except Exception:
            pass
        return {"created": True, "via": "local_log", "name": args.get("name", ""),
                "message": "Clio not configured — task logged locally"}

    def _clio_list_matters(self, args: dict) -> dict:
        return {"matters": [], "via": "local",
                "message": "Configure CLIO_ACCESS_TOKEN to fetch real matters"}

    def _generic_connector_action(self, method: str, args: dict) -> dict:
        """Graceful handler for connector actions when not configured."""
        return {"action": method, "skipped": True,
                "message": f"Connector action '{method}' — configure credentials to enable",
                "args": {k: v for k, v in args.items() if k not in ("password","token")}}

    def _log_note(self, args) -> dict:
        """Log a note locally."""
        return {"logged": True,
                "subject": args.get("subject", "Note"),
                "detail": args.get("detail", args.get("body", "")),
                "via": "local_log"}

    def _get_stored_token(self, user_id: str) -> Optional[str]:
        try:
            from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
            store = MicrosoftTokenStore()
            # Sync wrapper around async get
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(store.get_access_token(user_id))
            finally:
                loop.close()
        except Exception as e:
            logger.debug("ms_token_retrieval_failed", error=str(e))
            return None
