"""
Retry + failure handling — wraps API/network calls with exponential backoff.
"""
from __future__ import annotations
import asyncio
import time
from functools import wraps
from typing import Callable, Optional, Tuple, Type
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


def retry_sync(
    max_attempts: int = 2,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
):
    """Decorator: retry sync function on failure."""
    def decorator(fn: Callable):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            last_exc = None
            for attempt in range(max_attempts):
                try:
                    return fn(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    if attempt < max_attempts - 1:
                        wait = delay * (backoff ** attempt)
                        logger.warning("retry_attempt", fn=fn.__name__,
                                       attempt=attempt+1, wait=wait, error=str(e)[:60])
                        time.sleep(wait)
            logger.error("retry_exhausted", fn=fn.__name__, attempts=max_attempts)
            raise last_exc
        return wrapper
    return decorator


def retry_async(
    max_attempts: int = 2,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
):
    """Decorator: retry async function on failure."""
    def decorator(fn: Callable):
        @wraps(fn)
        async def wrapper(*args, **kwargs):
            last_exc = None
            for attempt in range(max_attempts):
                try:
                    return await fn(*args, **kwargs)
                except exceptions as e:
                    last_exc = e
                    if attempt < max_attempts - 1:
                        wait = delay * (backoff ** attempt)
                        logger.warning("async_retry_attempt", fn=fn.__name__,
                                       attempt=attempt+1, wait=wait, error=str(e)[:60])
                        await asyncio.sleep(wait)
            logger.error("async_retry_exhausted", fn=fn.__name__, attempts=max_attempts)
            raise last_exc
        return wrapper
    return decorator


async def with_token_refresh(
    execute_fn: Callable,
    refresh_fn: Callable,
    user_id: str,
    max_retries: int = 1,
):
    """
    Execute an API call. On 401/auth error, refresh token and retry once.

    Usage:
        result = await with_token_refresh(
            execute_fn=lambda tok: connector.execute(action, args, ctx_with_token(tok)),
            refresh_fn=lambda: token_store.refresh(user_id),
            user_id=user_id,
        )
    """
    for attempt in range(max_retries + 1):
        try:
            token  = await refresh_fn() if attempt > 0 else None
            result = await execute_fn(token)

            # Detect auth failure patterns
            is_auth_fail = (
                hasattr(result, 'error') and result.error and
                any(p in result.error.lower() for p in
                    ("401", "unauthorized", "not connected", "invalid token",
                     "token expired", "auth failed"))
            )

            if is_auth_fail and attempt < max_retries:
                logger.warning("token_refresh_triggered", user_id=user_id,
                               attempt=attempt+1)
                continue

            return result

        except Exception as e:
            err = str(e).lower()
            if attempt < max_retries and any(
                p in err for p in ("401", "unauthorized", "expired", "invalid")
            ):
                logger.warning("auth_error_refreshing", error=str(e)[:60])
                continue
            raise

    return result
