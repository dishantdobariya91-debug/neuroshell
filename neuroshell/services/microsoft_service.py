"""Microsoft Graph API service — hardened with timeouts and PKCE-ready."""
from __future__ import annotations
import urllib.parse
from typing import Any, Dict, List, Optional
import httpx
from neuroshell.core.config import get_settings
from neuroshell.core.errors import AuthError
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)
GRAPH_BASE = "https://graph.microsoft.com/v1.0"
AUTH_BASE  = "https://login.microsoftonline.com"
_TIMEOUT   = httpx.Timeout(timeout=20.0, connect=5.0)


class MicrosoftService:
    def __init__(self):
        s = get_settings()
        self._client_id     = s.microsoft_client_id
        self._client_secret = s.microsoft_client_secret
        self._tenant_id     = s.microsoft_tenant_id
        self._redirect_uri  = s.microsoft_redirect_uri

    def get_auth_url(self, state: str = "") -> str:
        """Return Microsoft OAuth URL. state is mandatory for CSRF protection."""
        if not state:
            import secrets
            state = secrets.token_urlsafe(32)
        params = {
            "client_id":     self._client_id,
            "response_type": "code",
            "redirect_uri":  self._redirect_uri,
            "response_mode": "query",
            "scope": "User.Read Mail.Send Calendars.ReadWrite ChannelMessage.Send offline_access",
            "state": state,
        }
        return f"{AUTH_BASE}/{self._tenant_id}/oauth2/v2.0/authorize?{urllib.parse.urlencode(params)}"

    async def exchange_code(self, code: str) -> Dict[str, Any]:
        """Exchange authorization code for tokens and user profile."""
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            token_resp = await client.post(
                f"{AUTH_BASE}/{self._tenant_id}/oauth2/v2.0/token",
                data={
                    "client_id":     self._client_id,
                    "client_secret": self._client_secret,
                    "code":          code,
                    "redirect_uri":  self._redirect_uri,
                    "grant_type":    "authorization_code",
                },
            )
            if token_resp.status_code == 400:
                err = token_resp.json().get("error_description", "Token exchange failed")
                raise AuthError(f"Microsoft auth failed: {err}")
            token_resp.raise_for_status()
            tokens = token_resp.json()

            profile_resp = await client.get(
                f"{GRAPH_BASE}/me",
                headers={"Authorization": f"Bearer {tokens['access_token']}"},
            )
            profile_resp.raise_for_status()
            profile = profile_resp.json()
            profile["_tokens"] = tokens
            return profile

    async def send_email(self, access_token: str, to: str, subject: str,
                          body: str, body_type: str = "Text") -> bool:
        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": body_type, "content": body},
                "toRecipients": [{"emailAddress": {"address": to}}],
            },
            "saveToSentItems": "true",
        }
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{GRAPH_BASE}/me/sendMail", json=payload,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.status_code == 202:
                logger.info("email_sent", to=to, subject=subject)
                return True
            logger.error("email_failed", status=resp.status_code, body=resp.text[:200])
            return False

    async def create_calendar_event(self, access_token: str, subject: str,
                                     start_iso: str, end_iso: str, body: str = "",
                                     attendees: Optional[List[str]] = None,
                                     timezone: str = "UTC") -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "subject": subject,
            "body":    {"contentType": "Text", "content": body},
            "start":   {"dateTime": start_iso, "timeZone": timezone},
            "end":     {"dateTime": end_iso,   "timeZone": timezone},
        }
        if attendees:
            payload["attendees"] = [{"emailAddress": {"address": a}, "type": "required"}
                                    for a in attendees]
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{GRAPH_BASE}/me/events", json=payload,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json()

    async def send_teams_message(self, access_token: str, team_id: str,
                                  channel_id: str, message: str) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                f"{GRAPH_BASE}/teams/{team_id}/channels/{channel_id}/messages",
                json={"body": {"content": message}},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json()

    async def list_calendar_events(self, access_token: str, top: int = 10) -> List[Dict[str, Any]]:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(
                f"{GRAPH_BASE}/me/events",
                params={"$top": top, "$orderby": "start/dateTime",
                        "$select": "subject,start,end,organizer"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json().get("value", [])
