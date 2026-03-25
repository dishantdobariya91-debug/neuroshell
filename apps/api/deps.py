"""FastAPI dependency injection utilities."""

from __future__ import annotations

from typing import Annotated, Optional

from fastapi import Depends, Header, HTTPException, status

from neuroshell.core.config import get_settings
from neuroshell.core.errors import AuthError, TokenExpiredError
from neuroshell.core.models import UserInfo
from neuroshell.core.security import decode_token


async def get_current_user(
    authorization: Annotated[Optional[str], Header()] = None,
) -> Optional[UserInfo]:
    """
    Decode the Bearer token and return the authenticated user.
    Returns None in local (non-cloud) mode.
    """
    settings = get_settings()

    if not settings.cloud_mode:
        # Local mode: no auth required, return a synthetic local user
        return UserInfo(
            id="local",
            email="local@neuroshell.local",
            display_name="Local User",
            permissions=["shell:read", "shell:write", "shell:dangerous"],
        )

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")

    token = authorization.split(" ", 1)[1]
    try:
        payload = decode_token(token)
    except TokenExpiredError:
        raise HTTPException(status_code=401, detail="Token expired")
    except AuthError as e:
        raise HTTPException(status_code=401, detail=str(e))

    from neuroshell.storage.repositories.users import UserRepository
    user = await UserRepository().find_by_id(payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found")
    return user


CurrentUser = Annotated[Optional[UserInfo], Depends(get_current_user)]


async def require_auth(user: CurrentUser) -> UserInfo:
    """Dependency that enforces authentication in cloud mode."""
    settings = get_settings()
    if settings.cloud_mode and user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


AuthRequired = Annotated[UserInfo, Depends(require_auth)]
