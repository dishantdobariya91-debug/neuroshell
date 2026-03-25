"""Tests for PBAC gap fixes: override support, high-risk forcing."""

from __future__ import annotations

import pytest
from neuroshell.pipeline.pbac import PBACEngine, HIGH_RISK_ACTIONS
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent


def _plan(action: str, risk: RiskLevel = RiskLevel.LOW,
          category: ActionCategory = ActionCategory.FILESYSTEM) -> ExecutionPlan:
    intent = ParsedIntent(raw_input=action, action=action, category=category)
    return ExecutionPlan(intent=intent, capability="test", method="test", risk_level=risk)


class TestPolicyOverride:
    def test_override_allows_denied_action(self):
        engine = PBACEngine(user_permissions=set(), override_actions={"delete_file"})
        plan   = _plan("delete_file", RiskLevel.HIGH)
        result = engine.evaluate(plan)
        assert result.allowed is True
        assert "override" in result.reason.lower()

    def test_override_does_not_affect_other_actions(self):
        engine = PBACEngine(user_permissions=set(), override_actions={"delete_file"})
        plan   = _plan("kill_process", RiskLevel.HIGH)
        result = engine.evaluate(plan)
        assert result.allowed is False  # kill_process not overridden

    def test_add_override_at_runtime(self):
        engine = PBACEngine(user_permissions=set())
        plan   = _plan("delete_file", RiskLevel.HIGH)
        assert engine.evaluate(plan).allowed is False
        engine.add_override("delete_file")
        assert engine.evaluate(plan).allowed is True

    def test_override_set_is_independent(self):
        e1 = PBACEngine(user_permissions=set(), override_actions={"action_a"})
        e2 = PBACEngine(user_permissions=set())
        plan = _plan("action_a", RiskLevel.HIGH)
        assert e1.evaluate(plan).allowed is True
        assert e2.evaluate(plan).allowed is False


class TestHighRiskActionForcesConfirmation:
    def test_delete_file_forces_confirmation(self):
        engine = PBACEngine()
        plan   = _plan("delete_file", RiskLevel.HIGH)
        result = engine.evaluate(plan)
        assert result.allowed is True
        assert plan.intent.requires_confirmation is True

    def test_kill_process_forces_confirmation(self):
        engine = PBACEngine()
        plan   = _plan("kill_process", RiskLevel.HIGH, ActionCategory.PROCESS)
        result = engine.evaluate(plan)
        assert result.allowed is True
        assert plan.intent.requires_confirmation is True

    def test_list_directory_does_not_force_confirmation(self):
        engine = PBACEngine()
        plan   = _plan("list_directory", RiskLevel.LOW)
        engine.evaluate(plan)
        assert plan.intent.requires_confirmation is False

    def test_high_risk_actions_set_is_non_empty(self):
        assert len(HIGH_RISK_ACTIONS) > 0


class TestMissingPermissionsReporting:
    def test_missing_perms_listed_in_decision(self):
        engine = PBACEngine(user_permissions={"shell:read"})
        plan   = _plan("kill_process", RiskLevel.HIGH, ActionCategory.PROCESS)
        result = engine.evaluate(plan)
        assert result.allowed is False
        assert len(result.missing_permissions) > 0
        assert "shell:dangerous" in result.missing_permissions

    def test_microsoft_missing_plugin_permission(self):
        engine = PBACEngine(user_permissions={"shell:read", "shell:write"})
        plan   = _plan("send_email", RiskLevel.MEDIUM, ActionCategory.MICROSOFT)
        result = engine.evaluate(plan)
        assert result.allowed is False
        assert "plugin:microsoft" in result.missing_permissions

    def test_required_permissions_always_listed(self):
        engine = PBACEngine()
        plan   = _plan("delete_file", RiskLevel.HIGH)
        result = engine.evaluate(plan)
        assert len(result.required_permissions) > 0


class TestGrantRevoke:
    def test_grant_then_allow(self):
        engine = PBACEngine(user_permissions={"shell:read", "shell:write"})
        plan   = _plan("kill_process", RiskLevel.HIGH, ActionCategory.PROCESS)
        assert engine.evaluate(plan).allowed is False
        engine.grant_permission("shell:dangerous")
        assert engine.evaluate(plan).allowed is True

    def test_revoke_then_deny(self):
        engine = PBACEngine()
        plan   = _plan("list_directory", RiskLevel.LOW)
        assert engine.evaluate(plan).allowed is True
        engine.revoke_permission("shell:read")
        assert engine.evaluate(plan).allowed is False
