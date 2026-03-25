"""
PBAC — Permission-Based Access Control (hardened).

Gap fixes:
  - Policy override support (allow_override_actions set)
  - Threshold configurable via settings
  - High-risk actions always require confirmation
  - Better missing_permissions reporting
"""

from __future__ import annotations

from typing import Dict, List, Optional, Set

from neuroshell.core.config import get_settings
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, PBACDecision

logger = get_logger(__name__)

# Permissions required per risk level
RISK_PERMISSIONS: Dict[RiskLevel, List[str]] = {
    RiskLevel.LOW:      ["shell:read"],
    RiskLevel.MEDIUM:   ["shell:read", "shell:write"],
    RiskLevel.HIGH:     ["shell:read", "shell:write", "shell:dangerous"],
    RiskLevel.CRITICAL: ["shell:read", "shell:write", "shell:dangerous", "shell:admin"],
}

# Connector category permission maps
CONNECTOR_PERMISSIONS = {
    "microsoft":   "plugin:microsoft",
    "gmail":       "plugin:gmail",
    "clio":        "plugin:clio",
    "salesforce":  "plugin:salesforce",
    "ringcentral": "plugin:ringcentral",
}

# Category-specific permission overrides
CATEGORY_PERMISSIONS: Dict[ActionCategory, List[str]] = {
    ActionCategory.MICROSOFT:    ["plugin:microsoft"],
    ActionCategory.SEARCH:       [],                    # no special perms — always allowed
    ActionCategory.WEB:          [],                    # no special perms
    ActionCategory.LAUNCHER:     ["shell:read"],        # needs shell access to launch
    ActionCategory.PYTHON:       ["shell:write"],       # code execution
    ActionCategory.UNKNOWN:      [],                    # fallback: no special perms
    ActionCategory.NETWORK:      ["network:outbound"],
    ActionCategory.SCHEDULER:    ["scheduler:write"],
    ActionCategory.NOTIFICATION: ["notify:send"],
    ActionCategory.SYSTEM:       ["shell:admin"],
}

# Actions that always require explicit confirmation regardless of permissions
HIGH_RISK_ACTIONS: Set[str] = {
    "delete_file", "kill_process", "cancel_task",
    "run_shell_command",  # prompt if destructive keywords present
}

# Default permissions for a local user session
DEFAULT_LOCAL_PERMISSIONS: Set[str] = {
    "shell:read", "shell:write", "shell:dangerous", "shell:admin",
    "filesystem:read", "filesystem:write",
    "process:read", "process:kill",
    "network:outbound",
    "plugin:microsoft",   # Microsoft 365 / SMTP
    "plugin:gmail",       # Gmail SMTP
    "plugin:clio",        # Clio legal
    "plugin:salesforce",  # Salesforce CRM
    "plugin:ringcentral", # RingCentral
    "scheduler:write", "notify:send", "network:outbound",
}


class PBACEngine:
    """
    Permission-Based Access Control engine.

    Improvements:
    - Configurable via settings (pbac_enabled flag)
    - Override list: specific actions can be explicitly permitted
    - High-risk actions always set requires_confirmation
    """

    def __init__(
        self,
        user_permissions: Optional[Set[str]] = None,
        override_actions: Optional[Set[str]] = None,
    ):
        settings = get_settings()
        self._enabled      = settings.pbac_enabled
        self._user_perms   = user_permissions if user_permissions is not None \
                             else set(DEFAULT_LOCAL_PERMISSIONS)
        # override_actions: actions explicitly allowed regardless of risk
        self._overrides    = override_actions or set()

    def evaluate(self, plan: ExecutionPlan) -> PBACDecision:
        if not self._enabled:
            return PBACDecision(allowed=True, reason="PBAC disabled")

        # Policy override: explicitly allowed actions bypass permission checks
        if plan.intent.action in self._overrides:
            logger.info("pbac_override_applied", action=plan.intent.action)
            return PBACDecision(allowed=True, reason="Policy override applied",
                                risk_level=plan.risk_level)

        required = self._collect_required(plan)
        missing  = required - self._user_perms

        if missing:
            reason = f"Missing permissions: {', '.join(sorted(missing))}"
            logger.warning("pbac_denied", plan_id=plan.id, action=plan.intent.action,
                           missing=sorted(missing))
            return PBACDecision(
                allowed=False, reason=reason,
                required_permissions=sorted(required),
                missing_permissions=sorted(missing),
                risk_level=plan.risk_level,
            )

        # Force confirmation for inherently dangerous actions
        if plan.intent.action in HIGH_RISK_ACTIONS:
            plan.intent.requires_confirmation = True

        logger.info("pbac_allowed", plan_id=plan.id, action=plan.intent.action,
                    risk=plan.risk_level)
        return PBACDecision(
            allowed=True, reason="All permissions satisfied",
            required_permissions=sorted(required),
            risk_level=plan.risk_level,
        )

    def _collect_required(self, plan: ExecutionPlan) -> Set[str]:
        required = set(RISK_PERMISSIONS.get(plan.risk_level, ["shell:read"]))
        category_perms = CATEGORY_PERMISSIONS.get(plan.intent.category, [])
        required.update(category_perms)
        return required

    def grant_permission(self, permission: str) -> None:
        self._user_perms.add(permission)

    def revoke_permission(self, permission: str) -> None:
        self._user_perms.discard(permission)

    def add_override(self, action: str) -> None:
        """Explicitly allow an action regardless of risk level."""
        self._overrides.add(action)
        logger.info("pbac_override_added", action=action)
