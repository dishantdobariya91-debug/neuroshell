"""NeuroShell FastAPI Application — production-hardened."""
from __future__ import annotations
import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from neuroshell.core.config import get_settings
from neuroshell.core.errors import AuthError, PBACDeniedError, PolicyBlockedError, TokenExpiredError
from neuroshell.core.logging import configure_logging, get_logger
from neuroshell.core.models import ApiResponse

logger = get_logger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Bootstrap connectors, plugins, and verify critical config
    from neuroshell.startup import bootstrap_platform
    await bootstrap_platform()
    configure_logging()
    logger.info("neuroshell_api_starting")
    settings = get_settings()
    if settings.is_development:
        try:
            from neuroshell.storage.db import create_all_tables
            await create_all_tables()
            logger.info("db_tables_ready")
        except Exception as e:
            logger.warning("db_init_failed", error=str(e))
    yield
    logger.info("neuroshell_api_stopping")
    from neuroshell.storage.db import dispose_engine
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="NeuroShell API",
        description="Cross-platform AI shell assistant — REST API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Rate limiting ─────────────────────────────────────────────────────────
    from neuroshell.ratelimit.middleware import RateLimitMiddleware
    app.add_middleware(RateLimitMiddleware)

    # ── Request logging ───────────────────────────────────────────────────────
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        import uuid
        request_id = str(uuid.uuid4())[:8]
        start = time.monotonic()
        response = await call_next(request)
        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration=round(time.monotonic() - start, 3),
            request_id=request_id,
        )
        response.headers["X-Request-ID"] = request_id
        return response

    # ── Exception handlers ─────────────────────────────────────────────────────
    @app.exception_handler(AuthError)
    async def auth_error_handler(request: Request, exc: AuthError):
        return JSONResponse(status_code=401,
            content=ApiResponse(success=False, error=exc.message).model_dump(mode="json"))

    @app.exception_handler(TokenExpiredError)
    async def token_expired_handler(request: Request, exc: TokenExpiredError):
        return JSONResponse(status_code=401,
            content=ApiResponse(success=False, error="Token expired").model_dump(mode="json"))

    @app.exception_handler(PBACDeniedError)
    async def pbac_error_handler(request: Request, exc: PBACDeniedError):
        return JSONResponse(status_code=403,
            content=ApiResponse(success=False, error=exc.message).model_dump(mode="json"))

    @app.exception_handler(PolicyBlockedError)
    async def policy_error_handler(request: Request, exc: PolicyBlockedError):
        return JSONResponse(status_code=403,
            content=ApiResponse(success=False, error=exc.message).model_dump(mode="json"))

    # ── Routers ───────────────────────────────────────────────────────────────
    from apps.api.routes import process, auth, plugins, health, microsoft, governance, billing, dashboard

    app.include_router(health.router,      prefix="/api/v1/health",      tags=["health"])
    app.include_router(auth.router,        prefix="/api/v1/auth",        tags=["auth"])
    app.include_router(process.router,     prefix="/api/v1/process",     tags=["process"])
    app.include_router(plugins.router,     prefix="/api/v1/plugins",     tags=["plugins"])
    app.include_router(microsoft.router,   prefix="/api/v1/microsoft",   tags=["microsoft"])
    app.include_router(governance.router,  prefix="/api/v1/governance",  tags=["governance"])
    app.include_router(billing.router,     prefix="/api/v1/billing",     tags=["billing"])

    return app


app = create_app()
