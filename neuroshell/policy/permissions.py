"""
Policy engine — permissions, risk rules, and approval requirements.

This is the same policy layer used by both Connect and Direct modes.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set
from neuroshell.core.enums import RiskLevel
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class PolicyDecision:
    allowed:     bool
    reason:      str = ""
    requires_confirmation: bool = False
    requires_dry_run:      bool = False
    risk_level:  RiskLevel = RiskLevel.LOW


# ── Risk classification ───────────────────────────────────────────────────────

HIGH_RISK_ACTIONS = {
    # Destructive
    "delete_file", "delete_directory", "kill_process", "format_disk",
    # Financial / legal
    "submit_payment", "sign_document", "file_legal_form",
    # Communication sends
    "send_email", "send_sms", "send_teams_message",
    # Server
    "restart_service", "stop_service", "reboot_server",
    # Data modification
    "update_record", "clio_update_matter", "sf_update_record",
}

CRITICAL_ACTIONS = {
    "drop_database", "delete_all_records", "rm_rf",
    "wipe_disk", "revoke_all_tokens",
}

ALWAYS_DRY_RUN_FIRST = {
    # Direct mode actions that MUST preview before executing
    "browser_form_submit", "ssh_run_script",
    "fill_uscis_form", "upload_to_portal",
}

# Domains approved for browser automation
BROWSER_ALLOWLIST = {
    "uscis.gov", "eoir.justice.gov", "login.microsoftonline.com",
    "accounts.google.com", "outlook.com", "outlook.office.com",
    "app.clio.com", "salesforce.com", "ringcentral.com",
    "localhost", "127.0.0.1",
}


class PolicyEngine:
    """Evaluate whether an action is allowed, and what guardrails apply."""

    def evaluate(self, action: str, risk_level: RiskLevel,
                  mode: str = "connect",
                  target_domain: Optional[str] = None) -> PolicyDecision:

        # Critical actions always blocked without explicit override
        if action in CRITICAL_ACTIONS:
            return PolicyDecision(allowed=False,
                                   reason=f"Critical action '{action}' requires admin override")

        # Browser automation domain check
        if mode == "direct" and target_domain:
            if not self._domain_allowed(target_domain):
                return PolicyDecision(
                    allowed=False,
                    reason=f"Domain '{target_domain}' not in browser automation allowlist. "
                           f"Approved: {', '.join(sorted(BROWSER_ALLOWLIST)[:5])}…",
                )

        requires_confirm = (
            risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL) or
            action in HIGH_RISK_ACTIONS
        )
        requires_dry = action in ALWAYS_DRY_RUN_FIRST

        return PolicyDecision(
            allowed=True,
            reason=f"Action '{action}' permitted in {mode} mode",
            requires_confirmation=requires_confirm,
            requires_dry_run=requires_dry,
            risk_level=risk_level,
        )

    def _domain_allowed(self, domain: str) -> bool:
        domain = domain.lower().rstrip("/")
        return any(domain.endswith(a) or domain == a for a in BROWSER_ALLOWLIST)

    @staticmethod
    def classify_risk(action: str) -> RiskLevel:
        if action in CRITICAL_ACTIONS:
            return RiskLevel.CRITICAL
        if action in HIGH_RISK_ACTIONS:
            return RiskLevel.HIGH
        if any(kw in action for kw in ("create", "update", "send", "write", "add")):
            return RiskLevel.MEDIUM
        return RiskLevel.LOW
