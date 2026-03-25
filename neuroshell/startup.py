"""
Platform startup — bootstraps connectors, plugins, and validates config.
Called at both CLI and API startup.
"""
from __future__ import annotations
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


async def bootstrap_platform() -> dict:
    """
    Full platform bootstrap. Returns status dict showing what is available.

    Run at:
      - FastAPI lifespan startup
      - CLI command execution start
    """
    status = {
        "connectors":   [],
        "direct_modes": [],
        "warnings":     [],
    }

    # ── Bootstrap connectors ──────────────────────────────────────────────
    try:
        from neuroshell.connectors.registry import bootstrap, list_names
        bootstrap()
        names = list_names()
        status["connectors"] = names
        logger.info("connectors_ready", count=len(names), names=names)
    except Exception as e:
        status["warnings"].append(f"Connector bootstrap failed: {e}")
        logger.warning("connector_bootstrap_failed", error=str(e))

    # ── Check direct mode availability ────────────────────────────────────
    # Playwright (browser automation)
    try:
        import playwright
        status["direct_modes"].append("browser")
    except ImportError:
        status["warnings"].append(
            "Browser automation unavailable. "
            "Run: pip install 'neuroshell[direct]' && playwright install chromium"
        )

    # Paramiko (SSH)
    try:
        import paramiko
        status["direct_modes"].append("ssh")
    except ImportError:
        status["warnings"].append(
            "SSH automation unavailable. "
            "Run: pip install 'neuroshell[direct]'"
        )

    # Local OS (always available)
    status["direct_modes"].append("local")

    # ── Validate critical config ──────────────────────────────────────────
    try:
        from neuroshell.core.config import get_settings
        s = get_settings()
        if not s.anthropic_api_key:
            status["warnings"].append(
                "ANTHROPIC_API_KEY not set — using rule-based parser"
            )
        if not s.neuroshell_secret_key or "changeme" in s.neuroshell_secret_key:
            status["warnings"].append(
                "NEUROSHELL_SECRET_KEY is default — change before production"
            )
    except Exception as e:
        status["warnings"].append(f"Config validation failed: {e}")

    logger.info("platform_ready",
                connectors=status["connectors"],
                direct_modes=status["direct_modes"],
                warnings=len(status["warnings"]))
    return status


def bootstrap_platform_sync() -> dict:
    """Synchronous wrapper for CLI use."""
    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # Already in async context — schedule as task
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(asyncio.run, bootstrap_platform())
                return future.result(timeout=10)
        else:
            return loop.run_until_complete(bootstrap_platform())
    except Exception:
        # Bootstrap failure must never crash the app
        try:
            from neuroshell.connectors.registry import bootstrap
            bootstrap()
        except Exception:
            pass
        return {"connectors": [], "direct_modes": ["local"], "warnings": []}
