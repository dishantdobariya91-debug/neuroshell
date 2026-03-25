"""
Rate limiting middleware — Redis-backed sliding window for multi-instance deployment.

Falls back to in-memory if Redis is unavailable (dev mode).
"""
from __future__ import annotations
import time
from collections import defaultdict, deque
from typing import Callable, Dict, Deque
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

RATE_LIMITS: Dict[str, tuple] = {
    "/api/v1/auth/login":               (10, 60),
    "/api/v1/auth/register":            (5,  300),
    "/api/v1/auth/refresh":             (20, 60),
    "/api/v1/auth/microsoft":           (5,  300),
    "/api/v1/auth/password/reset":      (3,  300),
    "/api/v1/process/run":              (60, 60),
    "default":                          (120, 60),
}

# In-memory fallback
_memory_log: Dict[str, Deque[float]] = defaultdict(deque)


def _redis_check(key: str, limit: int, window: int) -> tuple[bool, int]:
    """Check rate limit using Redis sliding window. Returns (allowed, retry_after)."""
    try:
        import redis
        from neuroshell.core.config import get_settings
        r = redis.from_url(get_settings().redis_url, decode_responses=True,
                           socket_connect_timeout=1, socket_timeout=1)
        pipe = r.pipeline()
        now  = time.time()
        pipe.zremrangebyscore(key, 0, now - window)
        pipe.zadd(key, {str(now): now})
        pipe.zcard(key)
        pipe.expire(key, window)
        results = pipe.execute()
        count   = results[2]
        if count > limit:
            oldest = r.zrange(key, 0, 0, withscores=True)
            retry_after = int(window - (now - oldest[0][1])) + 1 if oldest else window
            return False, retry_after
        return True, 0
    except Exception:
        return None, 0  # Redis unavailable — signal fallback


def _memory_check(key: str, limit: int, window: int) -> tuple[bool, int]:
    """In-memory sliding window fallback."""
    now = time.time()
    log = _memory_log[key]
    while log and log[0] < now - window:
        log.popleft()
    if len(log) >= limit:
        retry_after = int(window - (now - log[0])) + 1
        return False, retry_after
    log.append(now)
    return True, 0


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        ip    = request.client.host if request.client else "unknown"
        path  = request.url.path
        key   = self._make_key(request)
        limit, window = self._get_limit(path)

        # Try Redis first, fall back to memory
        allowed, retry_after = _redis_check(key, limit, window)
        if allowed is None:
            allowed, retry_after = _memory_check(key, limit, window)

        if not allowed:
            logger.warning("rate_limit_exceeded", path=path, ip=ip, limit=limit)
            return JSONResponse(
                status_code=429,
                content={"success": False, "error": "Rate limit exceeded.",
                         "retry_after_seconds": retry_after},
                headers={"Retry-After": str(retry_after),
                         "X-RateLimit-Limit": str(limit)},
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"]  = str(limit)
        response.headers["X-RateLimit-Window"] = str(window)
        return response

    def _make_key(self, request) -> str:
        ip = request.client.host if request.client else "unknown"
        return f"ratelimit:{ip}:{request.url.path}"

    def _get_limit(self, path: str) -> tuple:
        for prefix, limits in RATE_LIMITS.items():
            if prefix != "default" and path.startswith(prefix):
                return limits
        return RATE_LIMITS["default"]
