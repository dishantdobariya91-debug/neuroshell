"""User repository with complete auth token CRUD."""
from __future__ import annotations
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlalchemy import select, update, delete
from neuroshell.core.models import UserInfo
from neuroshell.storage.db import get_db_session
from neuroshell.storage.models import (
    UserModel, PasswordResetTokenModel,
    EmailVerificationTokenModel, OAuthStateModel,
)

def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

def _now(): return datetime.now(timezone.utc)


class UserRepository:
    # ── Users ──────────────────────────────────────────────────────────────────
    async def create(self, email: str, hashed_password: str,
                     display_name: str = "", auth_provider: str = "local") -> UserInfo:
        async with get_db_session() as db:
            user = UserModel(email=email, hashed_password=hashed_password,
                             display_name=display_name, auth_provider=auth_provider)
            db.add(user); await db.flush()
            return self._to_info(user)

    async def find_by_email(self, email: str) -> Optional[UserInfo]:
        async with get_db_session() as db:
            r = await db.execute(select(UserModel).where(UserModel.email == email))
            u = r.scalar_one_or_none()
            return self._to_info(u) if u else None

    async def find_by_id(self, user_id: str) -> Optional[UserInfo]:
        async with get_db_session() as db:
            r = await db.execute(select(UserModel).where(UserModel.id == user_id))
            u = r.scalar_one_or_none()
            return self._to_info(u) if u else None

    async def get_hashed_password(self, user_id: str) -> str:
        async with get_db_session() as db:
            r = await db.execute(select(UserModel).where(UserModel.id == user_id))
            u = r.scalar_one_or_none()
            return u.hashed_password if u else ""

    async def update_password(self, user_id: str, hashed_password: str) -> None:
        async with get_db_session() as db:
            await db.execute(update(UserModel).where(UserModel.id == user_id)
                             .values(hashed_password=hashed_password))

    async def set_email_verified(self, user_id: str, verified: bool = True) -> None:
        async with get_db_session() as db:
            await db.execute(update(UserModel).where(UserModel.id == user_id)
                             .values(email_verified=verified))

    async def deactivate(self, user_id: str) -> None:
        async with get_db_session() as db:
            await db.execute(update(UserModel).where(UserModel.id == user_id)
                             .values(is_active=False))

    # ── Password reset tokens ─────────────────────────────────────────────────
    async def create_password_reset_token(self, user_id: str,
                                           ttl_hours: int = 1) -> str:
        token = secrets.token_urlsafe(32)
        expires = _now() + timedelta(hours=ttl_hours)
        async with get_db_session() as db:
            # Invalidate previous tokens
            await db.execute(update(PasswordResetTokenModel)
                             .where(PasswordResetTokenModel.user_id == user_id)
                             .values(consumed=True))
            db.add(PasswordResetTokenModel(user_id=user_id, token_hash=_hash(token),
                                           expires_at=expires))
        return token

    async def get_valid_password_reset_token(self, token: str) -> Optional[str]:
        """Return user_id if token is valid and not consumed/expired."""
        async with get_db_session() as db:
            r = await db.execute(
                select(PasswordResetTokenModel)
                .where(PasswordResetTokenModel.token_hash == _hash(token),
                       PasswordResetTokenModel.consumed == False,
                       PasswordResetTokenModel.expires_at > _now())
            )
            row = r.scalar_one_or_none()
            return row.user_id if row else None

    async def consume_password_reset_token(self, token: str) -> None:
        async with get_db_session() as db:
            await db.execute(update(PasswordResetTokenModel)
                             .where(PasswordResetTokenModel.token_hash == _hash(token))
                             .values(consumed=True))

    # ── Email verification tokens ─────────────────────────────────────────────
    async def create_email_verification_token(self, user_id: str,
                                               ttl_hours: int = 24) -> str:
        token = secrets.token_urlsafe(32)
        expires = _now() + timedelta(hours=ttl_hours)
        async with get_db_session() as db:
            db.add(EmailVerificationTokenModel(user_id=user_id, token_hash=_hash(token),
                                               expires_at=expires))
        return token

    async def get_valid_email_verification_token(self, token: str) -> Optional[str]:
        async with get_db_session() as db:
            r = await db.execute(
                select(EmailVerificationTokenModel)
                .where(EmailVerificationTokenModel.token_hash == _hash(token),
                       EmailVerificationTokenModel.consumed == False,
                       EmailVerificationTokenModel.expires_at > _now())
            )
            row = r.scalar_one_or_none()
            return row.user_id if row else None

    async def consume_email_verification_token(self, token: str) -> None:
        async with get_db_session() as db:
            await db.execute(update(EmailVerificationTokenModel)
                             .where(EmailVerificationTokenModel.token_hash == _hash(token))
                             .values(consumed=True))

    # ── OAuth state ───────────────────────────────────────────────────────────
    async def create_oauth_state(self, provider: str = "microsoft",
                                  ttl_minutes: int = 10) -> str:
        state   = secrets.token_urlsafe(32)
        expires = _now() + timedelta(minutes=ttl_minutes)
        async with get_db_session() as db:
            db.add(OAuthStateModel(state=state, provider=provider, expires_at=expires))
        return state

    async def validate_and_consume_oauth_state(self, state: str,
                                                provider: str = "microsoft") -> bool:
        """Return True and mark consumed if state is valid. False if invalid/expired."""
        async with get_db_session() as db:
            r = await db.execute(
                select(OAuthStateModel)
                .where(OAuthStateModel.state == state,
                       OAuthStateModel.provider == provider,
                       OAuthStateModel.consumed == False,
                       OAuthStateModel.expires_at > _now())
            )
            row = r.scalar_one_or_none()
            if not row:
                return False
            await db.execute(update(OAuthStateModel)
                             .where(OAuthStateModel.state == state)
                             .values(consumed=True))
            return True

    def _to_info(self, model: UserModel) -> UserInfo:
        return UserInfo(id=model.id, email=model.email, display_name=model.display_name,
                        is_active=model.is_active, created_at=model.created_at)
