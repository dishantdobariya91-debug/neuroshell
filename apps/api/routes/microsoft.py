"""Microsoft Graph integration routes — fully wired with token storage."""
from __future__ import annotations
from fastapi import APIRouter
from pydantic import BaseModel
from typing import List, Optional
from apps.api.deps import AuthRequired, CurrentUser
from neuroshell.core.models import ApiResponse

router = APIRouter()


class SendEmailRequest(BaseModel):
    to: str; subject: str; body: str; body_type: str = "Text"

class CreateEventRequest(BaseModel):
    subject: str; start_iso: str; end_iso: str
    body: str = ""; attendees: List[str] = []; timezone: str = "UTC"

class TeamsMessageRequest(BaseModel):
    team_id: str; channel_id: str; message: str


@router.post("/email/send", response_model=ApiResponse)
async def send_email(body: SendEmailRequest, user: AuthRequired):
    token = await _get_ms_token(user.id)
    from neuroshell.services.microsoft_service import MicrosoftService
    ok = await MicrosoftService().send_email(token, body.to, body.subject, body.body, body.body_type)
    return ApiResponse(success=ok, data={"sent": ok})

@router.post("/calendar/events", response_model=ApiResponse)
async def create_event(body: CreateEventRequest, user: AuthRequired):
    token = await _get_ms_token(user.id)
    from neuroshell.services.microsoft_service import MicrosoftService
    event = await MicrosoftService().create_calendar_event(
        token, body.subject, body.start_iso, body.end_iso,
        body.body, body.attendees, body.timezone)
    return ApiResponse(success=True, data=event)

@router.get("/calendar/events", response_model=ApiResponse)
async def list_events(user: AuthRequired, top: int = 10):
    token = await _get_ms_token(user.id)
    from neuroshell.services.microsoft_service import MicrosoftService
    events = await MicrosoftService().list_calendar_events(token, top=top)
    return ApiResponse(success=True, data={"events": events, "count": len(events)})

@router.post("/teams/message", response_model=ApiResponse)
async def send_teams_message(body: TeamsMessageRequest, user: AuthRequired):
    token = await _get_ms_token(user.id)
    from neuroshell.services.microsoft_service import MicrosoftService
    result = await MicrosoftService().send_teams_message(
        token, body.team_id, body.channel_id, body.message)
    return ApiResponse(success=True, data=result)

@router.get("/status", response_model=ApiResponse)
async def ms_auth_status(user: AuthRequired):
    """Check if user has connected Microsoft account."""
    from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
    connected = await MicrosoftTokenStore().has_token(user.id)
    return ApiResponse(success=True, data={
        "connected": connected,
        "user_id": user.id,
        "message": "Run `neuro auth microsoft` to connect." if not connected else "Connected."
    })

@router.delete("/disconnect", response_model=ApiResponse)
async def ms_disconnect(user: AuthRequired):
    """Disconnect Microsoft account (revoke tokens)."""
    from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
    await MicrosoftTokenStore().delete(user.id)
    return ApiResponse(success=True, data={"disconnected": True})


async def _get_ms_token(user_id: str) -> str:
    """Retrieve stored Microsoft access token — fully implemented."""
    from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
    from neuroshell.core.errors import AuthError
    store = MicrosoftTokenStore()
    token = await store.get_access_token(user_id)
    if not token:
        raise AuthError(
            "Microsoft account not connected. "
            "Call GET /api/v1/auth/microsoft/authorize to begin OAuth flow."
        )
    return token
