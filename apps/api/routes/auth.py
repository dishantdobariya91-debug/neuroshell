"""Auth routes — production-grade with CSRF state validation."""
from __future__ import annotations
from fastapi import APIRouter
from pydantic import BaseModel
from neuroshell.core.config import get_settings
from neuroshell.core.models import ApiResponse
from apps.api.deps import AuthRequired

router = APIRouter()


class LoginRequest(BaseModel):
    email: str; password: str

class RegisterRequest(BaseModel):
    email: str; password: str; display_name: str = ""

class PasswordResetRequest(BaseModel):
    email: str

class PasswordResetConfirm(BaseModel):
    token: str; new_password: str

class EmailVerifyRequest(BaseModel):
    token: str

class LogoutRequest(BaseModel):
    refresh_token: str = ""


@router.post("/login", response_model=ApiResponse)
async def login(body: LoginRequest):
    from neuroshell.services.auth_service import AuthService
    tokens = await AuthService().login(body.email, body.password)
    return ApiResponse(success=True, data=tokens)


@router.post("/register", response_model=ApiResponse)
async def register(body: RegisterRequest):
    from neuroshell.services.auth_service import AuthService
    svc  = AuthService()
    user = await svc.register(body.email, body.password, body.display_name)
    # Issue email verification token (send email in production)
    ev_token = await svc.request_email_verification(user.id)
    return ApiResponse(success=True, data={
        "user":  user.model_dump(),
        "message": "Registration successful. Check your email to verify your account.",
        **({"dev_email_token": ev_token} if get_settings().is_development else {}),
    })


@router.post("/logout", response_model=ApiResponse)
async def logout(body: LogoutRequest, user: AuthRequired):
    from neuroshell.services.auth_service import AuthService
    if body.refresh_token:
        await AuthService().logout(body.refresh_token)
    return ApiResponse(success=True, data={"logged_out": True})


@router.post("/refresh", response_model=ApiResponse)
async def refresh(body: dict):
    from neuroshell.services.auth_service import AuthService
    tokens = await AuthService().refresh(body.get("refresh_token", ""))
    return ApiResponse(success=True, data=tokens)


@router.get("/me", response_model=ApiResponse)
async def get_me(user: AuthRequired):
    return ApiResponse(success=True, data=user.model_dump())


@router.post("/password/reset/request", response_model=ApiResponse)
async def request_password_reset(body: PasswordResetRequest):
    from neuroshell.services.auth_service import AuthService
    token = await AuthService().request_password_reset(body.email)
    # In production: send email with token link
    response = {"message": "If that email exists, a reset link has been sent."}
    if get_settings().is_development:
        response["dev_token"] = token   # Only in dev
    return ApiResponse(success=True, data=response)


@router.post("/password/reset/confirm", response_model=ApiResponse)
async def confirm_password_reset(body: PasswordResetConfirm):
    from neuroshell.services.auth_service import AuthService
    ok = await AuthService().confirm_password_reset(body.token, body.new_password)
    return ApiResponse(success=ok, data={"reset": ok})


@router.post("/email/verify", response_model=ApiResponse)
async def verify_email(body: EmailVerifyRequest):
    from neuroshell.services.auth_service import AuthService
    ok = await AuthService().verify_email(body.token)
    return ApiResponse(success=ok, data={"verified": ok})


@router.post("/email/resend-verification", response_model=ApiResponse)
async def resend_email_verification(user: AuthRequired):
    from neuroshell.services.auth_service import AuthService
    token = await AuthService().request_email_verification(user.id)
    return ApiResponse(success=True, data={
        "message": "Verification email sent.",
        **({"dev_token": token} if get_settings().is_development else {}),
    })


# ── Microsoft OAuth with CSRF state validation ─────────────────────────────────

@router.get("/microsoft/authorize", response_model=ApiResponse)
async def microsoft_authorize():
    """Return Microsoft auth URL with server-generated CSRF state."""
    from neuroshell.services.microsoft_service import MicrosoftService
    from neuroshell.storage.repositories.users import UserRepository
    # Generate and persist CSRF state
    state = await UserRepository().create_oauth_state(provider="microsoft", ttl_minutes=10)
    url   = MicrosoftService().get_auth_url(state=state)
    return ApiResponse(success=True, data={"auth_url": url, "state": state,
                                            "expires_in_seconds": 600})


@router.get("/microsoft/callback", response_model=ApiResponse)
async def microsoft_callback(code: str, state: str = ""):
    """Handle Microsoft OAuth callback with state validation."""
    from neuroshell.services.auth_service import AuthService
    if not state:
        return ApiResponse(success=False, error="Missing state parameter — possible CSRF attack")
    tokens = await AuthService().microsoft_callback(code, state=state)
    return ApiResponse(success=True, data=tokens)
