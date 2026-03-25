"""Token service — JWT creation/validation with expiry tracking."""
from __future__ import annotations
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from neuroshell.core.errors import AuthError, TokenExpiredError
from neuroshell.core.security import create_access_token, create_refresh_token, decode_token


class TokenService:
    @staticmethod
    def create_pair(user_id: str, email: str) -> Dict[str, str]:
        payload = {"sub": user_id, "email": email}
        return {
            "access_token":  create_access_token(payload),
            "refresh_token": create_refresh_token(payload),
            "token_type":    "bearer",
        }

    @staticmethod
    def validate_access_token(token: str) -> Dict[str, Any]:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise AuthError("Not an access token")
        return payload

    @staticmethod
    def validate_refresh_token(token: str) -> Dict[str, Any]:
        payload = decode_token(token)
        if payload.get("type") != "refresh":
            raise AuthError("Not a refresh token")
        return payload

    @staticmethod
    def is_expired(token: str) -> bool:
        try:
            decode_token(token)
            return False
        except (TokenExpiredError, AuthError):
            return True
        except Exception:
            return True

    @staticmethod
    def get_expiry(token: str) -> Optional[datetime]:
        try:
            payload = decode_token(token)
            exp = payload.get("exp")
            if exp:
                return datetime.fromtimestamp(exp, tz=timezone.utc)
        except Exception:
            pass
        return None

    @staticmethod
    def hash_token(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()
