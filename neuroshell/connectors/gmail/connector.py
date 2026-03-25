"""Gmail / SMTP connector — send email via Gmail App Password."""
from __future__ import annotations
from typing import Any, Dict
from neuroshell.connectors.base import BaseConnector, ConnectorContext, ConnectorResult
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class GmailConnector(BaseConnector):
    name              = "gmail"
    display_name      = "Gmail / SMTP"
    requires_oauth    = False
    supported_actions = [
        "send_email", "send_gmail",
    ]

    async def authenticate(self, ctx: ConnectorContext) -> ConnectorContext:
        # SMTP uses env vars / .env — no OAuth needed
        return ctx

    async def validate_permissions(self, action: str, ctx: ConnectorContext) -> bool:
        from neuroshell.services.smtp_service import SMTPEmailService  # type: ignore
        return SMTPEmailService().is_configured()

    async def dry_run(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        from neuroshell.services.smtp_service import SMTPEmailService  # type: ignore
        configured = SMTPEmailService().is_configured()
        return self._ok(action, {
            "dry_run":    True,
            "configured": configured,
            "to":         args.get("to", ""),
            "subject":    args.get("subject", ""),
            "message":    "Would send via Gmail SMTP" if configured
                          else "SMTP not configured — add to .env",
        })

    async def execute(self, action: str, args: Dict, ctx: ConnectorContext) -> ConnectorResult:
        try:
            from neuroshell.services.smtp_service import SMTPEmailService  # type: ignore
            smtp = SMTPEmailService()
            if not smtp.is_configured():
                return self._err(action,
                    "Gmail SMTP not configured. Add SMTP_USER and SMTP_PASSWORD to .env")
            to      = args.get("to", args.get("recipient", ""))
            subject = args.get("subject", "(no subject)")
            body    = args.get("body", args.get("message", ""))
            smtp.send_email(to, subject, body)
            return self._ok(action,
                {"sent": True, "to": to, "subject": subject, "via": "smtp_gmail"},
                evidence={"smtp_host": "smtp.gmail.com", "method": "starttls"})
        except Exception as e:
            logger.error("gmail_send_failed", error=str(e))
            return self._err(action, str(e))

    async def verify(self, result: ConnectorResult, ctx: ConnectorContext) -> ConnectorResult:
        if result.success:
            result.evidence["verified"] = True
        return result
