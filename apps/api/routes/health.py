"""Health and readiness check routes."""

from __future__ import annotations

import time

from fastapi import APIRouter
from neuroshell.core.models import ApiResponse

router = APIRouter()
_start_time = time.time()


@router.get("/", response_model=ApiResponse)
async def health():
    """Basic liveness check."""
    return ApiResponse(success=True, data={"status": "ok"})


@router.get("/ready", response_model=ApiResponse)
async def readiness():
    """Readiness check — verifies DB and Redis connectivity."""
    checks = {"api": "ok"}

    # DB check
    try:
        from neuroshell.storage.db import engine
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {str(e)[:40]}"

    # Redis check
    try:
        import redis.asyncio as aioredis
        from neuroshell.core.config import get_settings
        r = aioredis.from_url(get_settings().redis_url)
        await r.ping()
        await r.aclose()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {str(e)[:40]}"

    ok = all(v == "ok" for v in checks.values())
    return ApiResponse(success=ok, data=checks)


@router.get("/info", response_model=ApiResponse)
async def info():
    """System info."""
    import platform
    from neuroshell.adapters.factory import get_platform_name
    return ApiResponse(success=True, data={
        "uptime_seconds": round(time.time() - _start_time),
        "platform":       get_platform_name(),
        "os":             platform.system(),
        "version":        "0.1.0",
    })
