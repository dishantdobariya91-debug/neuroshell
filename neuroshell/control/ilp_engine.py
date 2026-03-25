"""
NPC-DCS-1.1  Intelligent Logic Pause (ILP) Execution Controller

ILP controls computational pacing based on uncertainty vs confidence:

    P = U / (I + U)           [pause ratio — NPC-DCS §4]

    ExecutionSpeed ∝ (1 − P)
    ValidationDepth ∝ P

    High uncertainty  → Slow, deeper validation
    High confidence   → Fast deterministic execution
    Critical instability → HOLD / BLOCK

Also implements NPC-PRO-1.1 §13 ILP↔PRO coupling:
    Speed_k = f_ILP(R_k)
    Low R_k → High responsiveness
    σ_k = 1 → Speed_max
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

from neuroshell.core.enums import ExecutionClass, RiskLevel
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan

logger = get_logger(__name__)


# ── Action duration estimates (seconds) ──────────────────────────────────────

ACTION_DURATIONS: Dict[str, float] = {
    # Fast — filesystem reads
    "list_directory":        0.1,
    "read_file":             0.2,
    "path_exists":           0.05,
    # Normal — writes, process ops
    "write_file":            1.5,
    "move_file":             1.5,
    "copy_file":             1.5,
    "list_processes":        1.0,
    "run_shell_command":     3.0,
    "start_process":         2.0,
    "send_notification":     1.5,
    "schedule_task":         2.0,
    "list_scheduled_tasks":  1.0,
    # Slow — destructive / network
    "delete_file":          12.0,  # slow by policy (review time)
    "kill_process":         11.0,
    "send_email":           10.0,
    "create_calendar_event": 8.0,
    "send_teams_message":    8.0,
    "cancel_task":          11.0,
}

CATEGORY_DURATIONS: Dict[str, float] = {
    "filesystem":    1.5,
    "process":       1.5,
    "shell":         3.0,
    "scheduler":     2.0,
    "network":      10.0,
    "microsoft":    10.0,
    "system":        2.0,
    "notification":  1.5,
    "clipboard":     1.0,
    "unknown":       3.0,
}

FAST_THRESHOLD = 1.0    # seconds
SLOW_THRESHOLD = 10.0   # seconds


@dataclass
class ILPResult:
    """
    ILP classification result — NPC-DCS-1.1 §4.
    """
    # Core ILP outputs
    pause_ratio:        float = 0.0   # P = U/(I+U)
    execution_speed:    float = 1.0   # 1-P
    validation_depth:   float = 0.0   # P
    execution_class:    ExecutionClass = ExecutionClass.NORMAL
    estimated_duration: float = 1.0
    hold:               bool = False   # HOLD/BLOCK if critical instability

    # Confidence components
    I_confidence: float = 1.0  # computational confidence
    U_uncertainty: float = 0.0  # computational uncertainty

    # Canonical hash (NPC-CAN-1.1)
    record_hash: str = ""


class ILPEngine:
    """
    NPC-DCS-1.1 Intelligent Logic Pause computation classifier.

    Replaces the simple threshold-based ILP with a proper
    confidence/uncertainty model that couples with PRO (§13).
    """

    FAST_THRESHOLD  = FAST_THRESHOLD
    SLOW_THRESHOLD  = SLOW_THRESHOLD

    def classify(self, plan: ExecutionPlan) -> ExecutionPlan:
        """
        Classify the plan's execution speed via ILP.

        Mutates and returns the plan with:
          - plan.execution_class updated
          - plan.estimated_duration_seconds updated
        """
        result = self.compute(plan)
        plan.execution_class        = result.execution_class
        plan.estimated_duration_seconds = result.estimated_duration
        return plan

    def compute(self, plan: ExecutionPlan) -> ILPResult:
        """
        Full ILP computation for a plan.

        Returns ILPResult with all NPC-DCS §4 fields.
        """
        # ── Estimate base duration ─────────────────────────────────────────
        duration = self._estimate_duration(plan)

        # ── I: computational confidence ────────────────────────────────────
        # High for known actions with good AI confidence; lower for unknowns
        I = self._compute_confidence(plan)

        # ── U: computational uncertainty ───────────────────────────────────
        # Higher for risky/unknown/slow actions
        U = self._compute_uncertainty(plan, duration)

        # ── P = U / (I + U) ────────────────────────────────────────────────
        P = U / (I + U) if (I + U) > 0 else 0.5

        # ── Speed & depth ──────────────────────────────────────────────────
        exec_speed      = 1.0 - P       # ∝ confidence
        validation_depth = P            # ∝ uncertainty

        # ── HOLD: critical instability ─────────────────────────────────────
        hold = (
            plan.risk_level == RiskLevel.CRITICAL
            and plan.intent.confidence < 0.5
        )

        # ── Execution class ────────────────────────────────────────────────
        exec_class = self._to_class(duration, P, plan)

        result = ILPResult(
            pause_ratio=round(P, 4),
            execution_speed=round(exec_speed, 4),
            validation_depth=round(validation_depth, 4),
            execution_class=exec_class,
            estimated_duration=round(duration, 3),
            hold=hold,
            I_confidence=round(I, 4),
            U_uncertainty=round(U, 4),
        )
        result.record_hash = _ilp_hash(result)

        logger.debug(
            "ilp_classify",
            action=plan.intent.action,
            P=result.pause_ratio,
            exec_class=exec_class,
            duration=duration,
            hold=hold,
        )
        return result

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _estimate_duration(self, plan: ExecutionPlan) -> float:
        action = plan.intent.action if plan.intent else "unknown"
        d = ACTION_DURATIONS.get(action)
        if d is not None:
            return d
        cat = plan.intent.category.value if plan.intent else "unknown"
        return CATEGORY_DURATIONS.get(cat, 3.0)

    def _compute_confidence(self, plan: ExecutionPlan) -> float:
        """
        I = AI parse confidence × action-known bonus × risk penalty.
        Returns I ∈ (0, 1].
        """
        ai_confidence = plan.intent.confidence if plan.intent else 0.5
        action_known  = 1.0 if plan.intent.action in ACTION_DURATIONS else 0.6
        risk_penalty  = {
            RiskLevel.LOW:      1.0,
            RiskLevel.MEDIUM:   0.8,
            RiskLevel.HIGH:     0.5,
            RiskLevel.CRITICAL: 0.2,
        }.get(plan.risk_level, 0.7)
        return max(0.01, ai_confidence * action_known * risk_penalty)

    def _compute_uncertainty(self, plan: ExecutionPlan, duration: float) -> float:
        """
        U = normalised duration × risk factor.
        Returns U ∈ (0, 1].
        """
        # Normalise duration to [0,1]
        norm_dur = min(1.0, duration / (self.SLOW_THRESHOLD * 2))
        risk_factor = {
            RiskLevel.LOW:      0.1,
            RiskLevel.MEDIUM:   0.3,
            RiskLevel.HIGH:     0.7,
            RiskLevel.CRITICAL: 1.0,
        }.get(plan.risk_level, 0.4)
        unknown_boost = 0.2 if plan.intent.action not in ACTION_DURATIONS else 0.0
        return min(1.0, norm_dur + risk_factor * 0.5 + unknown_boost)

    def _to_class(
        self, duration: float, P: float, plan: ExecutionPlan
    ) -> ExecutionClass:
        """
        Map (duration, pause_ratio) → ExecutionClass.

        High P (high uncertainty) → forces SLOW for deeper validation.
        Low P (high confidence)   → may upgrade to FAST.
        """
        if P > 0.7:
            return ExecutionClass.SLOW
        if duration < self.FAST_THRESHOLD and P < 0.2:
            return ExecutionClass.FAST
        if duration >= self.SLOW_THRESHOLD:
            return ExecutionClass.SLOW
        return ExecutionClass.NORMAL


def _ilp_hash(result: ILPResult) -> str:
    data = {k: v for k, v in vars(result).items() if k != "record_hash"}
    canonical = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()
