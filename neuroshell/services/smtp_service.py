"""SMTP email service — Gmail/any SMTP provider fallback."""
from __future__ import annotations
import os, ssl, smtplib
from pathlib import Path
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


def _load_env() -> None:
    env_path = Path(__file__).parent.parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())


_load_env()


class SMTPEmailService:
    def __init__(self):
        self._host     = os.environ.get("SMTP_HOST", "smtp.gmail.com")
        self._port     = int(os.environ.get("SMTP_PORT", 587))
        self._user     = os.environ.get("SMTP_USER", "")
        self._password = os.environ.get("SMTP_PASSWORD", "")
        self._from     = os.environ.get("SMTP_FROM", self._user)
        self._enabled  = os.environ.get("SMTP_ENABLED", "false").lower() == "true"

    def is_configured(self) -> bool:
        return self._enabled and bool(self._user) and bool(self._password)

    def send_email(self, to: str, subject: str, body: str,
                   body_type: str = "plain") -> bool:
        msg = MIMEMultipart()
        msg["Subject"] = subject
        msg["From"]    = self._from
        msg["To"]      = to
        msg.attach(MIMEText(body, body_type))
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode    = ssl.CERT_NONE
        with smtplib.SMTP(self._host, self._port) as s:
            s.starttls(context=ctx)
            s.login(self._user, self._password)
            s.sendmail(self._from, to, msg.as_string())
        logger.info("smtp_email_sent", to=to, subject=subject)
        return True
