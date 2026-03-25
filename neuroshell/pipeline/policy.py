"""
Policy Engine — block known-dangerous patterns regardless of permissions.

This is a safety net separate from PBAC. PBAC is about user permissions;
Policy is about actions that are always restricted regardless of who asks.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, PolicyDecision

logger = get_logger(__name__)

# (reason_label, lambda plan -> bool)
# If any rule returns True, the action is BLOCKED.
BLOCK_RULES: List[Tuple[str, object]] = [
    # Never allow shell commands that look like fork bombs
    (
        "fork_bomb_pattern",
        lambda p: (
            p.capability == "shell"
            and ":(){ :|:& };:" in p.args.get("command", "")
        ),
    ),
    # Block recursive deletion of root
    (
        "root_deletion",
        lambda p: (
            p.intent.action == "delete_file"
            and p.args.get("path", "") in ("/", "C:\\", "C:/")
        ),
    ),
    # Block direct registry writes unless explicitly permitted
    (
        "registry_write_without_admin",
        lambda p: (
            p.capability == "shell"
            and "HKEY_LOCAL_MACHINE" in p.args.get("command", "").upper()
            and p.risk_level != RiskLevel.CRITICAL
        ),
    ),
]

# Patterns that require audit logging but are not blocked
AUDIT_RULES: List[Tuple[str, object]] = [
    ("critical_risk_action", lambda p: p.risk_level == RiskLevel.CRITICAL),
    ("process_kill",         lambda p: p.intent.action == "kill_process"),
    ("file_delete",          lambda p: p.intent.action == "delete_file"),
    ("scheduled_task_write", lambda p: p.capability == "scheduler" and p.method == "schedule"),
]


class PolicyEngine:
    def evaluate(self, plan: ExecutionPlan) -> PolicyDecision:
        # Check block rules
        for label, rule in BLOCK_RULES:
            try:
                if rule(plan):
                    logger.warning("policy_blocked", rule=label, plan_id=plan.id)
                    return PolicyDecision(
                        allowed=False,
                        blocked_reason=f"Policy rule '{label}' blocked this action.",
                        requires_audit=True,
                    )
            except Exception:
                pass

        # Check audit rules
        warnings = []
        requires_audit = False
        for label, rule in AUDIT_RULES:
            try:
                if rule(plan):
                    requires_audit = True
                    warnings.append(f"Audit required: {label}")
            except Exception:
                pass

        return PolicyDecision(
            allowed=True,
            warnings=warnings,
            requires_audit=requires_audit,
        )
