"""Unit tests for Intelligent Load Prioritization."""

import pytest
from neuroshell.core.enums import ActionCategory, ExecutionClass
from neuroshell.core.models import ExecutionPlan, ParsedIntent
from neuroshell.pipeline.ilp import ILPEngine


def _plan(action: str, category: ActionCategory = ActionCategory.FILESYSTEM) -> ExecutionPlan:
    intent = ParsedIntent(raw_input=action, action=action, category=category)
    return ExecutionPlan(intent=intent, capability="test", method="test")


def test_list_directory_is_fast():
    engine = ILPEngine()
    plan   = engine.classify(_plan("list_directory"))
    assert plan.execution_class == ExecutionClass.FAST


def test_run_shell_is_normal():
    engine = ILPEngine()
    plan   = engine.classify(_plan("run_shell_command", ActionCategory.SHELL))
    assert plan.execution_class == ExecutionClass.NORMAL


def test_send_email_is_slow():
    engine = ILPEngine()
    plan   = engine.classify(_plan("send_email", ActionCategory.MICROSOFT))
    assert plan.execution_class == ExecutionClass.SLOW


def test_duration_is_set():
    engine = ILPEngine()
    plan   = engine.classify(_plan("list_directory"))
    assert plan.estimated_duration_seconds > 0


def test_unknown_action_defaults_to_normal():
    engine = ILPEngine()
    plan   = engine.classify(_plan("some_unknown_action"))
    assert plan.execution_class == ExecutionClass.NORMAL
