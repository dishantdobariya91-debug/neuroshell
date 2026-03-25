"""
NeuroPause — Timing Safety Gate

For dangerous or destructive actions, NeuroPause inserts a mandatory
delay and optionally requires explicit user confirmation before execution
proceeds. This creates a human-in-the-loop checkpoint.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

from neuroshell.core.config import get_settings
from neuroshell.core.enums import PauseReason, RiskLevel
from neuroshell.core.errors import NeuroPauseCancelledError
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, NeuroPauseGate

logger = get_logger(__name__)


class NeuroPauseEngine:
    """
    Insert timing gates and confirmation prompts before risky execution.

    Risk thresholds:
      - HIGH    → delay + confirmation prompt
      - CRITICAL → longer delay + mandatory confirmation + warning banner
    """

    # Delay (seconds) per risk level
    DELAYS: dict = {
        RiskLevel.LOW:      0.0,
        RiskLevel.MEDIUM:   0.0,
        RiskLevel.HIGH:     3.0,
        RiskLevel.CRITICAL: 5.0,
    }

    def __init__(self):
        settings = get_settings()
        self._enabled = settings.neuropause_enabled
        self._base_delay = settings.neuropause_delay_seconds
        self._require_confirm = settings.require_confirm_destructive

    def evaluate(self, plan: ExecutionPlan) -> NeuroPauseGate:
        """Determine whether and how long to pause before execution."""
        if not self._enabled:
            return NeuroPauseGate(should_pause=False)

        risk = plan.risk_level

        if risk == RiskLevel.LOW or risk == RiskLevel.MEDIUM:
            return NeuroPauseGate(should_pause=False)

        delay = self.DELAYS.get(risk, self._base_delay)
        require_confirm = risk == RiskLevel.CRITICAL or (
            risk == RiskLevel.HIGH and self._require_confirm
        )

        reason = PauseReason.HIGH_RISK if risk == RiskLevel.HIGH else PauseReason.DESTRUCTIVE

        return NeuroPauseGate(
            should_pause=True,
            delay_seconds=delay,
            reason=reason,
            message=self._build_message(plan, risk),
            require_explicit_confirm=require_confirm,
        )

    def execute_gate(
        self,
        gate: NeuroPauseGate,
        confirm_fn: Optional[Callable[[str], bool]] = None,
    ) -> None:
        """
        Apply the gate: sleep the delay, then optionally ask for confirmation.

        Args:
            gate: The NeuroPauseGate produced by evaluate().
            confirm_fn: A callable that takes a message and returns True/False.
                        Defaults to a CLI prompt if None.

        Raises:
            NeuroPauseCancelledError: If the user declines or the gate blocks.
        """
        if not gate.should_pause:
            return

        logger.warning(
            "neuropause_triggered",
            delay=gate.delay_seconds,
            reason=gate.reason,
            require_confirm=gate.require_explicit_confirm,
        )

        if gate.delay_seconds > 0:
            time.sleep(gate.delay_seconds)

        if gate.require_explicit_confirm:
            fn = confirm_fn or self._cli_confirm
            confirmed = fn(gate.message)
            if not confirmed:
                logger.info("neuropause_cancelled_by_user")
                raise NeuroPauseCancelledError()

    def _build_message(self, plan: ExecutionPlan, risk: RiskLevel) -> str:
        summary = plan.intent.natural_language_summary or plan.intent.action
        risk_label = "⚠️  HIGH RISK" if risk == RiskLevel.HIGH else "🚨 CRITICAL"
        return (
            f"{risk_label}: You are about to execute: '{summary}'\n"
            f"Action: {plan.intent.action}  |  Risk: {risk.value.upper()}\n"
            "Type 'yes' to continue or anything else to cancel."
        )

    @staticmethod
    def _cli_confirm(message: str) -> bool:
        print(f"\n{message}")
        try:
            answer = input("Confirm [yes/no]: ").strip().lower()
            return answer in ("yes", "y")
        except (EOFError, KeyboardInterrupt):
            return False
