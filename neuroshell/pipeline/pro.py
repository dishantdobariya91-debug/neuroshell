"""
PipelineOrchestrator — full pipeline with Connect/Direct routing.

Flow:
  Input → Parser → Planner → Policy → PBAC → NeuroPause
        → Router (Connect or Direct?) → Execute → Verify → Audit
"""
from __future__ import annotations
import time
from typing import Callable, Optional, Set
from neuroshell.core.config import get_settings
from neuroshell.core.enums import ExecutionStatus, RiskLevel
from neuroshell.core.errors import PBACDeniedError
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionResult
from neuroshell.utils.progress import execution_trace

logger = get_logger(__name__)


class PipelineOrchestrator:
    def __init__(
        self,
        confirm_fn:        Optional[Callable[[str], bool]] = None,
        user_permissions:  Optional[Set[str]]              = None,
        user_id:           str = "local",
        verbose:           bool = False,
    ):
        self._settings        = get_settings()
        self._confirm_fn      = confirm_fn or self._default_confirm
        self._user_permissions = user_permissions
        self._user_id         = user_id
        self._verbose         = verbose

    def run(self, raw_input: str, dry_run: bool = False) -> ExecutionResult:
        logger.info("pipeline_start", input=raw_input[:80])
        start = time.monotonic()
        with execution_trace(raw_input, verbose=self._verbose) as prog:
            return self._run_with_progress(raw_input, start, prog, dry_run)

    def _run_with_progress(self, raw_input: str, start: float,
                            prog, dry_run: bool) -> ExecutionResult:
        from neuroshell.pipeline.parser import IntentParser, FallbackParser
        from neuroshell.pipeline.planner import Planner
        from neuroshell.pipeline.pbac import PBACEngine
        from neuroshell.pipeline.neuropause import NeuroPauseEngine
        from neuroshell.pipeline.policy import PolicyEngine
        from neuroshell.pipeline.executor import Executor
        from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode, execute_connect
        from neuroshell.audit.logger import get_audit_logger
        import asyncio

        audit = get_audit_logger()

        # ── Parse ─────────────────────────────────────────────────────────
        prog.start("parse", "Understanding your command…")
        try:
            parser = IntentParser() if self._settings.anthropic_api_key else FallbackParser()
            intent = parser.parse(raw_input)
            prog.done("parse", f"✔ {intent.action} — {intent.confidence:.0%} confident")
        except Exception as e:
            prog.fail("parse", str(e)[:60])
            return self._error_result(raw_input, f"Parse error: {e}", start)

        # ── Plan ──────────────────────────────────────────────────────────
        prog.start("plan", "Building execution plan…")
        try:
            plan = Planner().plan(intent)
            prog.done("plan", f"{plan.capability}.{plan.method} [{plan.risk_level.value}]")
        except Exception as e:
            prog.fail("plan", str(e)[:60])
            return self._error_result(raw_input, f"Planning error: {e}", start)

        # ── Route ─────────────────────────────────────────────────────────
        prog.start("route", "Selecting best execution mode…")
        router   = ExecutionRouter()
        decision = router.route(plan, dry_run=dry_run)
        if decision.mode == ExecutionMode.BLOCKED:
            prog.blocked("route", decision.reason[:80])
            audit.log(intent.action, "blocked", "blocked", self._user_id,
                      risk_level=plan.risk_level.value, error=decision.reason)
            return self._blocked_result(raw_input, decision.reason, start)

        mode_label = (f"[green]connect[/green] → {decision.connector}"
                      if decision.mode == ExecutionMode.CONNECT
                      else f"[cyan]direct[/cyan] → {plan.capability}")
        prog.done("route", mode_label)

        # ── Policy ────────────────────────────────────────────────────────
        prog.start("policy", "Checking safety policy…")
        try:
            policy_result = PolicyEngine().evaluate(plan)
            if not policy_result.allowed:
                prog.blocked("policy", policy_result.reason or "policy denied")
                return self._blocked_result(raw_input, policy_result.reason, start)
            prog.done("policy", "✔ Safe to execute")
        except Exception as e:
            prog.fail("policy", str(e)[:60])
            return self._error_result(raw_input, str(e), start)

        # ── PBAC ──────────────────────────────────────────────────────────
        prog.start("pbac", "Verifying permissions…")
        try:
            pbac   = PBACEngine(user_permissions=self._user_permissions)
            result = pbac.evaluate(plan)
            if not result.allowed:
                prog.blocked("pbac", f"missing: {', '.join(result.missing_permissions[:3])}")
                return self._blocked_result(raw_input, result.reason, start)
            prog.done("pbac", "✔ All permissions satisfied")
        except PBACDeniedError as e:
            prog.blocked("pbac", str(e)[:60])
            return self._blocked_result(raw_input, str(e), start)

        # ── Confirmation ──────────────────────────────────────────────────
        if plan.intent.requires_confirmation and not dry_run:
            prog.start("confirm", "⚠  High-risk action — awaiting your confirmation…")
            msg = (f"[{plan.risk_level.value.upper()} RISK] "
                   f"{plan.capability}.{plan.method} — Continue?")
            if not self._confirm_fn(msg):
                prog.blocked("confirm", "cancelled by user")
                return self._blocked_result(raw_input, "Cancelled by user", start)
            prog.done("confirm", "confirmed")

        # ── NeuroPause ────────────────────────────────────────────────────
        prog.start("neuropause", "Applying safety check…")
        try:
            pause = NeuroPauseEngine()
            gate  = pause.evaluate(plan)
            delay = gate.delay_seconds or 0
            if delay > 0:
                pause.execute_gate(gate, confirm_fn=self._confirm_fn)
                prog.done("neuropause", f"{delay:.1f}s safety delay")
            else:
                prog.done("neuropause", "fast path")
        except Exception as e:
            prog.fail("neuropause", str(e)[:60])
            return self._error_result(raw_input, str(e), start)

        # ── Execute (Connect or Direct) ────────────────────────────────────
        prog.start("execute", f"Executing via {decision.mode.value}…")
        try:
            if decision.mode == ExecutionMode.CONNECT:
                exec_result = asyncio.run(
                    execute_connect(plan, decision, user_id=self._user_id)
                )
            else:
                exec_result = Executor().execute(plan)

            duration = time.monotonic() - start

            if exec_result.status == ExecutionStatus.SUCCESS:
                G = (exec_result.metadata or {}).get("ugl", {}).get("G", 0)
                prog.done("execute", f"done in {exec_result.duration_seconds:.2f}s  G={G:.2f}")
            elif exec_result.status == ExecutionStatus.BLOCKED:
                prog.blocked("execute", exec_result.error or "blocked")
            else:
                prog.fail("execute", (exec_result.error or "failed")[:60])

            # Add routing metadata
            if exec_result.metadata is None:
                exec_result.metadata = {}
            exec_result.metadata["mode"]     = decision.mode.value
            exec_result.metadata["connector"] = decision.connector or ""
            exec_result.metadata["reason"]   = decision.reason

            # Audit
            audit.log(
                action     = intent.action,
                mode       = decision.mode.value,
                status     = exec_result.status.value,
                user_id    = self._user_id,
                connector  = decision.connector or "",
                capability = plan.capability,
                risk_level = plan.risk_level.value,
                duration_s = exec_result.duration_seconds,
                evidence   = exec_result.metadata,
                error      = exec_result.error or "",
            )

            prog.print_summary(exec_result.status.value, duration)
            logger.info("pipeline_complete", status=exec_result.status,
                        mode=decision.mode.value, duration=round(duration, 3))
            return exec_result

        except Exception as e:
            prog.fail("execute", str(e)[:80])
            return self._error_result(raw_input, str(e), start)

    def _default_confirm(self, message: str) -> bool:
        if not self._settings.require_confirm_destructive:
            return True
        from rich.prompt import Confirm
        return Confirm.ask(f"[yellow]{message}[/yellow]", default=False)

    def _error_result(self, raw: str, error: str, start: float) -> ExecutionResult:
        from neuroshell.core.enums import Platform
        from neuroshell.adapters.factory import get_platform_name
        logger.error("pipeline_error", error=error[:120])
        return ExecutionResult(
            plan_id="pipeline_error", status=ExecutionStatus.FAILED,
            error=error, duration_seconds=round(time.monotonic()-start, 3),
            platform=Platform(get_platform_name()),
        )

    def _blocked_result(self, raw: str, reason: str, start: float) -> ExecutionResult:
        from neuroshell.core.enums import Platform
        from neuroshell.adapters.factory import get_platform_name
        logger.warning("pipeline_blocked", reason=reason[:120])
        return ExecutionResult(
            plan_id="pipeline_blocked", status=ExecutionStatus.BLOCKED,
            error=reason, duration_seconds=round(time.monotonic()-start, 3),
            platform=Platform(get_platform_name()),
        )
