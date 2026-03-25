"""Unit tests for the policy engine."""

import pytest
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent
from neuroshell.pipeline.policy import PolicyEngine


def _plan(action: str, capability: str = "filesystem", method: str = "test",
          risk: RiskLevel = RiskLevel.LOW, args: dict = None) -> ExecutionPlan:
    intent = ParsedIntent(raw_input=action, action=action, category=ActionCategory.FILESYSTEM)
    return ExecutionPlan(
        intent=intent, capability=capability, method=method,
        risk_level=risk, args=args or {}
    )


def test_normal_action_allowed():
    engine = PolicyEngine()
    result = engine.evaluate(_plan("list_directory"))
    assert result.allowed is True


def test_fork_bomb_blocked():
    engine = PolicyEngine()
    plan   = _plan("run_shell_command", capability="shell", args={"command": ":(){ :|:& };:"})
    result = engine.evaluate(plan)
    assert result.allowed is False
    assert "fork_bomb" in result.blocked_reason


def test_root_deletion_blocked():
    engine = PolicyEngine()
    plan   = _plan("delete_file", args={"path": "/"})
    result = engine.evaluate(plan)
    assert result.allowed is False


def test_critical_action_requires_audit():
    engine = PolicyEngine()
    plan   = _plan("modify_system", risk=RiskLevel.CRITICAL)
    result = engine.evaluate(plan)
    assert result.allowed is True
    assert result.requires_audit is True


def test_kill_process_requires_audit():
    engine = PolicyEngine()
    plan   = _plan("kill_process")
    result = engine.evaluate(plan)
    assert result.requires_audit is True
