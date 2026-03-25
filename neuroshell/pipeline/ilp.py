"""
ILP — Intelligent Load Prioritization

Classifies execution plans into FAST / NORMAL / SLOW tiers and
adjusts execution behavior (timeouts, resource limits, worker routing)
accordingly.
"""

from __future__ import annotations

from neuroshell.core.enums import ActionCategory, ExecutionClass
from neuroshell.core.models import ExecutionPlan

# Estimated durations (seconds) by action
ACTION_ESTIMATES: dict = {
    "list_directory":       0.1,
    "read_file":            0.2,
    "list_processes":       0.5,
    "run_shell_command":    2.0,
    "write_file":           0.3,
    "delete_file":          0.3,
    "kill_process":         0.5,
    "start_process":        1.0,
    "schedule_task":        1.0,
    "send_notification":    0.5,
    "send_email":          10.0,
    "create_calendar_event": 5.0,
    "send_teams_message":   5.0,
}

# Category defaults when no specific action match
CATEGORY_DEFAULTS: dict = {
    ActionCategory.FILESYSTEM:   1.5,
    ActionCategory.PROCESS:      1.5,
    ActionCategory.SHELL:        3.0,
    ActionCategory.SCHEDULER:    2.0,
    ActionCategory.NETWORK:     10.0,
    ActionCategory.MICROSOFT:   10.0,
    ActionCategory.SYSTEM:       2.0,
    ActionCategory.NOTIFICATION: 1.5,
}


class ILPEngine:
    """
    Classify an execution plan into a speed tier.

    FAST   < 1 s   → run inline, no worker queue
    NORMAL 1–10 s  → run in thread pool or short queue
    SLOW   > 10 s  → dispatch to Celery worker
    """

    FAST_THRESHOLD = 1.0
    SLOW_THRESHOLD = 10.0

    def classify(self, plan: ExecutionPlan) -> ExecutionPlan:
        """Mutate and return the plan with execution_class and estimated_duration set."""
        estimate = self._estimate_duration(plan)
        exec_class = self._to_class(estimate)

        plan.estimated_duration_seconds = estimate
        plan.execution_class = exec_class
        return plan

    def _estimate_duration(self, plan: ExecutionPlan) -> float:
        action_est = ACTION_ESTIMATES.get(plan.intent.action)
        if action_est is not None:
            return action_est
        return CATEGORY_DEFAULTS.get(plan.intent.category, 3.0)

    def _to_class(self, seconds: float) -> ExecutionClass:
        if seconds < self.FAST_THRESHOLD:
            return ExecutionClass.FAST
        if seconds < self.SLOW_THRESHOLD:
            return ExecutionClass.NORMAL
        return ExecutionClass.SLOW
