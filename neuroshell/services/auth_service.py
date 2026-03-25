"""Authentication service — production-hardened with DB-backed token flows."""
from __future__ import annotations
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from neuroshell.core.errors import AuthError
from neuroshell.core.logging import get_logger
from neuroshell.core.models import UserInfo
from neuroshell.core.security import (create_access_token, create_refresh_token,
                                       decode_token, hash_password, verify_password)

logger = get_logger(__name__)

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    async def register(self, email: str, password: str, display_name: str = "") -> UserInfo:
        from neuroshell.storage.repositories.users import UserRepository
        repo = UserRepository()
        if await repo.find_by_email(email):
            raise AuthError(f"Account already exists: {email}")
        user = await repo.create(email=email, hashed_password=hash_password(password),
                                  display_name=display_name)
        logger.info("user_registered", user_id=user.id)
        return user

    async def login(self, email: str, password: str) -> dict:
        from neuroshell.storage.repositories.users import UserRepository
        repo = UserRepository()
        user = await repo.find_by_email(email)
        if not user or not verify_password(password, await repo.get_hashed_password(user.id)):
            raise AuthError("Invalid credentials")
        logger.info("user_login", user_id=user.id)
        return await self._issue_tokens(user)

    async def logout(self, refresh_token: str) -> None:
        try:
            payload = decode_token(refresh_token)
            if payload.get("type") == "refresh":
                await self._revoke_refresh_token(refresh_token, payload["sub"])
        except Exception:
            pass

    async def refresh(self, refresh_token: str) -> dict:
        payload = decode_token(refresh_token)
        if payload.get("type") != "refresh":
            raise AuthError("Not a refresh token")
        if await self._is_revoked(refresh_token):
            raise AuthError("Refresh token has been revoked")
        from neuroshell.storage.repositories.users import UserRepository
        user = await UserRepository().find_by_id(payload["sub"])
        if not user or not user.is_active:
            raise AuthError("User not found or inactive")
        await self._revoke_refresh_token(refresh_token, user.id)
        return await self._issue_tokens(user)

    # ── Password reset (DB-backed) ────────────────────────────────────────────
    async def request_password_reset(self, email: str) -> str:
        """Generate and store DB-backed reset token. Returns token for email sending."""
        from neuroshell.storage.repositories.users import UserRepository
        repo = UserRepository()
        user = await repo.find_by_email(email)
        if not user:
            # Don't reveal whether email exists — return dummy token
            return secrets.token_urlsafe(32)
        token = await repo.create_password_reset_token(user.id, ttl_hours=1)
        logger.info("password_reset_requested", user_id=user.id)
        return token

    async def confirm_password_reset(self, token: str, new_password: str) -> bool:
        from neuroshell.storage.repositories.users import UserRepository
        repo    = UserRepository()
        user_id = await repo.get_valid_password_reset_token(token)
        if not user_id:
            raise AuthError("Invalid or expired reset token")
        await repo.update_password(user_id, hash_password(new_password))
        await repo.consume_password_reset_token(token)
        logger.info("password_reset_completed", user_id=user_id)
        return True

    # ── Email verification (DB-backed) ────────────────────────────────────────
    async def request_email_verification(self, user_id: str) -> str:
        """Create and return an email verification token."""
        from neuroshell.storage.repositories.users import UserRepository
        token = await UserRepository().create_email_verification_token(user_id, ttl_hours=24)
        logger.info("email_verification_requested", user_id=user_id)
        return token

    async def verify_email(self, token: str) -> bool:
        from neuroshell.storage.repositories.users import UserRepository
        repo    = UserRepository()
        user_id = await repo.get_valid_email_verification_token(token)
        if not user_id:
            raise AuthError("Invalid or expired email verification token")
        await repo.set_email_verified(user_id, True)
        await repo.consume_email_verification_token(token)
        logger.info("email_verified", user_id=user_id)
        return True

    # ── Microsoft OAuth ───────────────────────────────────────────────────────
    async def microsoft_callback(self, code: str, state: str = "") -> dict:
        # Validate CSRF state if provided
        if state:
            from neuroshell.storage.repositories.users import UserRepository
            valid = await UserRepository().validate_and_consume_oauth_state(state)
            if not valid:
                raise AuthError("Invalid or expired OAuth state — possible CSRF attack")

        from neuroshell.services.microsoft_service import MicrosoftService
        profile = await MicrosoftService().exchange_code(code)
        email   = profile.get("mail") or profile.get("userPrincipalName", "")
        from neuroshell.storage.repositories.users import UserRepository
        repo = UserRepository()
        user = await repo.find_by_email(email)
        if not user:
            user = await repo.create(email=email, hashed_password="",
                                      display_name=profile.get("displayName", ""),
                                      auth_provider="microsoft")
        tokens = profile.get("_tokens", {})
        if tokens:
            from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
            await MicrosoftTokenStore().save(
                user.id,
                access_token  = tokens.get("access_token", ""),
                refresh_token = tokens.get("refresh_token", ""),
                expires_in    = tokens.get("expires_in", 3600),
                scope         = tokens.get("scope", ""),
            )
        return await self._issue_tokens(user)

    # ── Token management ──────────────────────────────────────────────────────
    async def _issue_tokens(self, user: UserInfo) -> dict:
        payload = {"sub": user.id, "email": user.email}
        access  = create_access_token(payload)
        refresh = create_refresh_token(payload)
        await self._store_refresh_token(user.id, refresh)
        return {"access_token": access, "refresh_token": refresh,
                "token_type": "bearer", "user": user.model_dump()}

    async def _store_refresh_token(self, user_id: str, token: str) -> None:
        from neuroshell.core.config import get_settings
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import RefreshTokenModel
        settings = get_settings()
        expires  = datetime.now(timezone.utc) + timedelta(days=settings.jwt_refresh_token_expire_days)
        try:
            async with get_db_session() as db:
                db.add(RefreshTokenModel(user_id=user_id, token_hash=_hash_token(token),
                                         expires_at=expires))
        except Exception as e:
            logger.warning("refresh_token_store_failed", error=str(e))

    async def _revoke_refresh_token(self, token: str, user_id: str) -> None:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import RefreshTokenModel
        from sqlalchemy import select
        try:
            async with get_db_session() as db:
                r = await db.execute(select(RefreshTokenModel)
                                     .where(RefreshTokenModel.token_hash == _hash_token(token)))
                row = r.scalar_one_or_none()
                if row:
                    row.revoked = True
        except Exception as e:
            logger.warning("token_revoke_failed", error=str(e))

    async def _is_revoked(self, token: str) -> bool:
        from neuroshell.storage.db import get_db_session
        from neuroshell.storage.models import RefreshTokenModel
        from sqlalchemy import select
        try:
            async with get_db_session() as db:
                r = await db.execute(select(RefreshTokenModel)
                                     .where(RefreshTokenModel.token_hash == _hash_token(token)))
                row = r.scalar_one_or_none()
                return row.revoked if row else False
        except Exception:
            return False
