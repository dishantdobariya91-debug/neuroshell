"""
Execution Router — Connect/Direct mode selection with fallback chain.

Logic:
  1. Does a registered connector support this action? → Connect
     a. If Connect auth fails and fallback allowed   → fallback to Direct
  2. Is Direct mode allowed by policy?               → Direct
  3. Otherwise                                       → Block + explain

Dry-run shows exactly which mode would be used and why.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional

from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, ExecutionResult

logger = get_logger(__name__)


class ExecutionMode(str, Enum):
    CONNECT = "connect"
    DIRECT  = "direct"
    BLOCKED = "blocked"


@dataclass
class RouteDecision:
    mode:          ExecutionMode
    connector:     Optional[str] = None
    engine:        str = ""           # browser | ssh | local  (for Direct)
    reason:        str = ""
    dry_run:       bool = False
    fallback_mode: Optional[str] = None   # "direct" if Connect can fall back
    metadata:      Dict[str, Any] = field(default_factory=dict)


# ── Direct engine caps that are always allowed ────────────────────────────────
_LOCAL_CAPS = {
    "filesystem", "process", "shell", "scheduler", "notification",
    "search", "web", "launcher", "terminal", "python",
}
_BROWSER_CAPS = {"browser", "web_automation"}
_SSH_CAPS     = {"ssh", "servers"}

# Action prefixes that map to browser/ssh even without capability hint
_BROWSER_ACTION_PREFIXES = {"fill_", "click_", "browser_", "portal_", "web_auto"}
_SSH_ACTION_PREFIXES     = {"ssh_", "remote_", "restart_remote", "stop_remote",
                             "start_remote", "deploy_", "collect_server"}


class ExecutionRouter:

    def route(self, plan: ExecutionPlan, dry_run: bool = False) -> RouteDecision:
        action = plan.intent.action

        # ── Step 1: Try Connect ────────────────────────────────────────────
        connector = self._find_connector(action)
        if connector:
            fb = "direct" if self._direct_allowed(plan) else None
            logger.info("router_connect", action=action, connector=connector.name,
                        fallback=fb)
            return RouteDecision(
                mode          = ExecutionMode.CONNECT,
                connector     = connector.name,
                engine        = "api",
                reason        = f"Connector '{connector.display_name}' handles {action}",
                dry_run       = dry_run,
                fallback_mode = fb,
                metadata      = {
                    "connector":  connector.name,
                    "display":    connector.display_name,
                    "fallback":   f"DIRECT/{self._select_engine(plan)}" if fb else "none",
                },
            )

        # ── Step 2: Try Direct ─────────────────────────────────────────────
        if self._direct_allowed(plan):
            engine = self._select_engine(plan)
            logger.info("router_direct", action=action, engine=engine,
                        capability=plan.capability)
            return RouteDecision(
                mode    = ExecutionMode.DIRECT,
                engine  = engine,
                reason  = (f"No connector for {action} — "
                            f"using Direct/{engine} ({plan.capability})"),
                dry_run = dry_run,
                metadata = {
                    "capability": plan.capability,
                    "method":     plan.method,
                    "engine":     engine,
                },
            )

        # ── Step 3: Block ──────────────────────────────────────────────────
        logger.warning("router_blocked", action=action,
                       capability=plan.capability)
        return RouteDecision(
            mode   = ExecutionMode.BLOCKED,
            reason = (
                f"No connector for '{action}' and Direct mode is not permitted "
                f"for capability '{plan.capability}'. "
                f"Available connectors: {self._available_connectors()}"
            ),
        )

    def _find_connector(self, action: str):
        try:
            from neuroshell.connectors.registry import find_for_action
            return find_for_action(action)
        except Exception:
            return None

    def _direct_allowed(self, plan: ExecutionPlan) -> bool:
        """Tighter policy: only approved capabilities/engines allowed in Direct."""
        from neuroshell.core.enums import RiskLevel

        # Critical risk always requires Connect (explicit human approval elsewhere)
        if plan.risk_level == RiskLevel.CRITICAL:
            return False

        # Local caps always allowed
        if plan.capability in _LOCAL_CAPS:
            return True

        # Browser/SSH allowed if policy permits
        if plan.capability in _BROWSER_CAPS | _SSH_CAPS:
            return True

        # Action prefix hints
        action = plan.intent.action
        if any(action.startswith(p) for p in _BROWSER_ACTION_PREFIXES | _SSH_ACTION_PREFIXES):
            return True

        # High-risk non-local capability → block without connector
        if plan.risk_level == RiskLevel.HIGH:
            return False

        return True

    def _select_engine(self, plan: ExecutionPlan) -> str:
        """Pick browser/ssh/local for Direct mode."""
        from neuroshell.direct.executor import DirectEngine, select_engine
        return select_engine(plan.intent.action, plan.capability).value

    def _available_connectors(self) -> str:
        try:
            from neuroshell.connectors.registry import list_names
            names = list_names()
            return ", ".join(names) if names else "none configured"
        except Exception:
            return "registry unavailable"


# ── Connect executor with fallback ───────────────────────────────────────────

async def execute_connect(
    plan: ExecutionPlan,
    decision: RouteDecision,
    user_id: str = "local",
) -> ExecutionResult:
    """Execute via connector. Falls back to Direct if connector unavailable."""
    from neuroshell.connectors.registry import get
    from neuroshell.connectors.base import ConnectorContext
    from neuroshell.core.enums import ExecutionStatus, Platform
    import time

    connector = get(decision.connector)
    if not connector:
        # Try fallback to Direct
        if decision.fallback_mode == "direct":
            logger.warning("connect_fallback_direct", reason="connector not found",
                           connector=decision.connector)
            return _execute_direct_fallback(plan, decision,
                                             reason=f"Connector '{decision.connector}' not found")
        from neuroshell.core.models import ExecutionResult as ER
        return ER(plan_id=plan.id, status=ExecutionStatus.FAILED,
                  error=f"Connector '{decision.connector}' not found",
                  platform=Platform.UNKNOWN)

    ctx   = ConnectorContext(user_id=user_id, dry_run=decision.dry_run)
    start = time.monotonic()

    try:
        if decision.dry_run:
            result = await connector.dry_run(plan.intent.action, plan.args, ctx)
        else:
            result = await connector.execute(plan.intent.action, plan.args, ctx)
            result = await connector.verify(result, ctx)

        duration = time.monotonic() - start

        # Connector auth failure → try Direct fallback
        if not result.success and decision.fallback_mode == "direct":
            auth_errors = ("not connected", "not configured", "invalid token",
                           "unauthorized", "auth failed")
            if any(e in result.error.lower() for e in auth_errors):
                logger.warning("connect_fallback_direct",
                               reason=result.error[:60],
                               connector=decision.connector)
                return _execute_direct_fallback(
                    plan, decision,
                    reason=f"Connect failed ({result.error[:60]}) — falling back to Direct"
                )

        status = ExecutionStatus.SUCCESS if result.success else ExecutionStatus.FAILED
        from neuroshell.core.models import ExecutionResult as ER
        return ER(
            plan_id=plan.id, status=status,
            output=result.data, error=result.error,
            duration_seconds=round(duration, 3),
            platform=Platform.UNKNOWN,
            metadata={
                "mode":      "connect",
                "connector": decision.connector,
                "engine":    "api",
                "evidence":  result.evidence,
                "fallback":  decision.fallback_mode or "none",
            },
        )
    except Exception as e:
        if decision.fallback_mode == "direct":
            logger.warning("connect_exception_fallback", error=str(e)[:60])
            return _execute_direct_fallback(plan, decision,
                                             reason=f"Connect exception: {e}")
        from neuroshell.core.models import ExecutionResult as ER
        return ER(plan_id=plan.id, status=ExecutionStatus.FAILED,
                  error=str(e), platform=Platform.UNKNOWN,
                  duration_seconds=round(time.monotonic()-start, 3))


def _execute_direct_fallback(
    plan: ExecutionPlan,
    decision: RouteDecision,
    reason: str = "",
) -> ExecutionResult:
    """Execute via Direct engine as fallback from Connect."""
    from neuroshell.direct.executor import DirectExecutor
    from neuroshell.core.enums import Platform
    logger.info("direct_fallback_executing", action=plan.intent.action,
                engine=decision.engine, reason=reason[:60])
    result = DirectExecutor().execute(plan)
    if result.metadata is None:
        result.metadata = {}
    result.metadata.update({
        "mode":            "direct_fallback",
        "original_mode":   "connect",
        "fallback_reason": reason,
        "engine":          decision.engine,
    })
    return result
