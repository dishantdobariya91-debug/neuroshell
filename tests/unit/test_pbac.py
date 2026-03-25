"""Unit tests for the PBAC engine."""

import pytest
from neuroshell.core.enums import ActionCategory, ExecutionClass, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent
from neuroshell.pipeline.pbac import PBACEngine


def _make_plan(action: str, risk: RiskLevel, category: ActionCategory = ActionCategory.FILESYSTEM) -> ExecutionPlan:
    intent = ParsedIntent(raw_input=action, action=action, category=category)
    return ExecutionPlan(intent=intent, capability="test", method="test", risk_level=risk)


def test_low_risk_allowed_by_default():
    engine = PBACEngine()
    plan   = _make_plan("list_directory", RiskLevel.LOW)
    result = engine.evaluate(plan)
    assert result.allowed is True


def test_high_risk_allowed_with_dangerous_permission():
    engine = PBACEngine(user_permissions={"shell:read", "shell:write", "shell:dangerous"})
    plan   = _make_plan("kill_process", RiskLevel.HIGH, ActionCategory.PROCESS)
    result = engine.evaluate(plan)
    assert result.allowed is True


def test_critical_risk_denied_without_admin():
    engine = PBACEngine(user_permissions={"shell:read", "shell:write", "shell:dangerous"})
    plan   = _make_plan("modify_registry", RiskLevel.CRITICAL)
    result = engine.evaluate(plan)
    assert result.allowed is False
    assert "shell:admin" in result.missing_permissions


def test_microsoft_plugin_denied_without_permission():
    engine = PBACEngine(user_permissions={"shell:read"})
    plan   = _make_plan("send_email", RiskLevel.MEDIUM, ActionCategory.MICROSOFT)
    result = engine.evaluate(plan)
    assert result.allowed is False
    assert "plugin:microsoft" in result.missing_permissions


def test_pbac_disabled_allows_all():
    import os
    os.environ["PBAC_ENABLED"] = "false"
    # Re-read settings
    from neuroshell.core.config import get_settings
    get_settings.cache_clear()
    engine = PBACEngine(user_permissions=set())
    plan   = _make_plan("anything", RiskLevel.CRITICAL)
    result = engine.evaluate(plan)
    assert result.allowed is True
    os.environ.pop("PBAC_ENABLED", None)
    get_settings.cache_clear()
