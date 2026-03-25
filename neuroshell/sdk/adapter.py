"""
NPC-SDK-1.0 v1.1  SDK Adapter Contract

Deterministic Execution & Evidence Interface Standard

SDK Adapters SHALL:
    - Be deterministic
    - Be atomic
    - Be replay-verifiable
    - Fail closed (default DENY on any error)
    - Preserve authority isolation

SDK Adapters SHALL NOT:
    - Grant authority
    - Modify governance decisions
    - Execute without evidence record
    - Proceed on STOP signal

STOP dominance: any STOP signal halts execution immediately.

This module defines the NeuroShell execution boundary that wraps
every capability call with PRO+ILP+UGL governance.
"""

from __future__ import annotations

import time
import traceback
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from neuroshell.chain.canonical import HashChain, canonical_hash
from neuroshell.control.ilp_engine import ILPEngine, ILPResult
from neuroshell.control.pro_engine import PRODecision, PROEngine
from neuroshell.core.enums import ExecutionStatus, RiskLevel
from neuroshell.core.errors import PolicyBlockedError
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, ExecutionResult
from neuroshell.governance.ugl import UGLEngine, UGLScore

logger = get_logger(__name__)


@dataclass
class SDKEvidenceRecord:
    """
    NPC-SDK-1.1 execution evidence record.

    Every irreversible execution MUST produce one of these.
    Immutable after creation (record_hash binds all fields).
    """
    plan_id:        str
    action:         str
    risk_level:     str
    exec_class:     str
    status:         str
    duration_s:     float
    platform:       str
    sigma_k:        float
    R_k:            float
    G:              float
    pause_ratio:    float
    override:       bool
    stability_ok:   bool
    chain_prev:     str
    record_hash:    str = ""

    def __post_init__(self):
        if not self.record_hash:
            self.record_hash = canonical_hash(self.__dict__)


# Per-session execution chain (in production this would be Redis-backed)
_SESSION_CHAIN = HashChain()


class SDKAdapter:
    """
    NPC-SDK-1.1 execution adapter.

    Wraps the Executor with the full governance stack:

        Plan
         → ILP classify (NPC-DCS-1.1)
         → PRO evaluate  (NPC-PRO-1.1)
         → UGL score     (UGL-1.1)
         → STOP check
         → Execute capability
         → Evidence record + chain append (NPC-CAN-1.1)
    """

    # Advisory STOP threshold — plans with G below this are held
    UGL_STOP_THRESHOLD = 0.08   # Threshold for STOP dominance
    # Note: Connect-mode API calls score ~0.10 for MEDIUM risk — intentionally above threshold

    def __init__(self):
        self._ilp  = ILPEngine()
        self._pro  = PROEngine()
        self._ugl  = UGLEngine()
        self._chain = _SESSION_CHAIN

    def execute(
        self,
        plan: ExecutionPlan,
        capability_fn: Callable[[str, Dict[str, Any]], Any],
    ) -> ExecutionResult:
        """
        Execute a plan through the full governance boundary.

        Args:
            plan:           The vetted ExecutionPlan.
            capability_fn:  The capability handler (method, args) → output.

        Returns:
            ExecutionResult with full evidence linkage.
        """
        from neuroshell.core.enums import Platform
        from neuroshell.adapters.factory import get_platform_name

        start = time.monotonic()

        # ── 1. ILP classify ────────────────────────────────────────────────
        ilp_result = self._ilp.compute(plan)
        plan = self._ilp.classify(plan)

        if ilp_result.hold:
            logger.warning("ilp_hold_triggered", plan_id=plan.id)
            return self._stop_result(plan, "ILP HOLD: critical instability detected")

        # ── 2. PRO evaluate ────────────────────────────────────────────────
        pro_decision = self._pro.evaluate(plan)

        if pro_decision.safety_hold:
            logger.warning("pro_safety_hold", plan_id=plan.id, sigma=pro_decision.sigma_k)
            return self._stop_result(plan, "PRO safety hold: override on critical risk")

        # ── 3. UGL score ───────────────────────────────────────────────────
        ugl_inputs = self._ugl.from_plan(plan, ilp_result, pro_decision)
        ugl_score  = self._ugl.evaluate(ugl_inputs)

        # ── 4. STOP dominance check ────────────────────────────────────────
        if ugl_score.G < self.UGL_STOP_THRESHOLD:
            logger.error(
                "ugl_stop_triggered",
                G=ugl_score.G,
                plan_id=plan.id,
                action=plan.intent.action,
            )
            return self._stop_result(
                plan,
                f"UGL STOP: governance score G={ugl_score.G:.3f} below "
                f"threshold {self.UGL_STOP_THRESHOLD}"
            )

        # ── 5. Execute (atomic, fail-closed) ──────────────────────────────
        output = None
        error  = None
        status = ExecutionStatus.FAILED
        try:
            output = capability_fn(plan.method, plan.args)
            status = ExecutionStatus.SUCCESS
        except PermissionError as e:
            error  = str(e)
            status = ExecutionStatus.BLOCKED
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            logger.error("sdk_execute_error", plan_id=plan.id, error=error,
                         tb=traceback.format_exc())

        duration = time.monotonic() - start

        # ── 6. Build evidence record ───────────────────────────────────────
        try:
            platform_name = get_platform_name()
        except Exception:
            platform_name = "unknown"

        evidence = SDKEvidenceRecord(
            plan_id=plan.id,
            action=plan.intent.action,
            risk_level=plan.risk_level.value,
            exec_class=plan.execution_class.value,
            status=status.value,
            duration_s=round(duration, 4),
            platform=platform_name,
            sigma_k=pro_decision.sigma_k,
            R_k=pro_decision.R_k,
            G=ugl_score.G,
            pause_ratio=ilp_result.pause_ratio,
            override=pro_decision.override_triggered,
            stability_ok=pro_decision.stability_ok,
            chain_prev=self._chain.head_hash,
        )

        # ── 7. Append to hash chain (NPC-CAN-1.1 §6.3) ────────────────────
        self._chain.append({
            "evidence_hash": evidence.record_hash,
            "plan_id":       plan.id,
            "action":        plan.intent.action,
            "status":        status.value,
        })

        # Record telemetry (fire-and-forget)
        try:
            from neuroshell.services.telemetry import record_execution
            record_execution({
                "action":      plan.intent.action,
                "category":    plan.intent.category.value if hasattr(plan.intent.category, "value") else str(plan.intent.category),
                "status":      result.status.value,
                "duration_s":  result.duration_seconds,
                "risk_level":  plan.risk_level.value if hasattr(plan.risk_level, "value") else str(plan.risk_level),
                "platform":    result.platform.value if hasattr(result.platform, "value") else str(result.platform),
                "exec_class":  plan.execution_class.value if hasattr(plan.execution_class, "value") else str(plan.execution_class),
                "error":       result.error,
                "governance_G": result.metadata.get("ugl", {}).get("G") if result.metadata else None,
            })
        except Exception:
            pass

        logger.info(
            "sdk_execution_complete",
            plan_id=plan.id,
            status=status,
            duration=round(duration, 3),
            G=ugl_score.G,
            R_k=pro_decision.R_k,
            sigma_k=pro_decision.sigma_k,
            chain_len=len(self._chain),
            evidence_hash=evidence.record_hash[:16],
        )

        try:
            platform_enum = Platform(platform_name)
        except ValueError:
            platform_enum = Platform.UNKNOWN

        return ExecutionResult(
            plan_id=plan.id,
            status=status,
            output=output,
            error=error,
            duration_seconds=round(duration, 4),
            platform=platform_enum,
            metadata={
                "pro":  {"sigma_k": pro_decision.sigma_k, "R_k": pro_decision.R_k,
                         "override": pro_decision.override_triggered},
                "ilp":  {"pause_ratio": ilp_result.pause_ratio,
                         "exec_class": ilp_result.execution_class.value},
                "ugl":  {"G": ugl_score.G, "C": ugl_score.C, "F": ugl_score.F,
                         "A": ugl_score.A, "K_eff": ugl_score.K_eff,
                         "permit": ugl_score.permit},
                "chain_head": self._chain.head_hash[:16],
                "evidence_hash": evidence.record_hash[:16],
            },
        )

    def get_chain_status(self) -> Dict[str, Any]:
        """Return chain integrity status for health checks."""
        return {
            "length": len(self._chain),
            "head_hash": self._chain.head_hash[:16],
            "valid": self._chain.verify(),
        }

    def _stop_result(self, plan: ExecutionPlan, reason: str) -> ExecutionResult:
        """Fail-closed STOP result — NPC-SDK-1.1 STOP dominance."""
        from neuroshell.core.enums import Platform
        logger.error("sdk_stop", plan_id=plan.id, reason=reason)
        return ExecutionResult(
            plan_id=plan.id,
            status=ExecutionStatus.BLOCKED,
            error=f"STOP: {reason}",
            platform=Platform.UNKNOWN,
        )
