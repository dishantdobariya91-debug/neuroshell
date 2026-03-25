"""Tests for planner gap fixes: Microsoft mapping, risk escalation, fallbacks."""

from __future__ import annotations

import pytest
from neuroshell.pipeline.planner import Planner, ACTION_MAP
from neuroshell.pipeline.parser import FallbackParser
from neuroshell.core.enums import ActionCategory, ExecutionClass, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent


def _intent(action: str, category: ActionCategory = ActionCategory.FILESYSTEM,
            confidence: float = 0.9) -> ParsedIntent:
    return ParsedIntent(raw_input=action, action=action, category=category,
                        confidence=confidence)


@pytest.fixture
def planner():
    return Planner()


class TestMicrosoftMapping:
    """All Microsoft actions must map to the microsoft capability."""

    @pytest.mark.parametrize("action", [
        "send_email", "send_outlook_email", "send_outlook",
        "create_calendar_event", "add_calendar_event",
        "schedule_meeting", "create_meeting",
        "list_calendar_events", "list_events",
        "send_teams_message", "teams_message", "send_teams",
    ])
    def test_microsoft_action_maps_to_microsoft_capability(self, planner, action):
        intent = _intent(action, ActionCategory.MICROSOFT)
        plan   = planner.plan(intent)
        assert plan.capability == "microsoft", \
            f"Action '{action}' should map to 'microsoft' capability, got '{plan.capability}'"

    def test_send_email_maps_to_send_email_method(self, planner):
        plan = planner.plan(_intent("send_email", ActionCategory.MICROSOFT))
        assert plan.method == "send_email"

    def test_create_event_maps_to_create_event_method(self, planner):
        plan = planner.plan(_intent("create_calendar_event", ActionCategory.MICROSOFT))
        assert plan.method == "create_event"

    def test_teams_message_maps_to_send_teams_method(self, planner):
        plan = planner.plan(_intent("send_teams_message", ActionCategory.MICROSOFT))
        assert plan.method == "send_teams"


class TestRiskLevels:
    def test_list_directory_is_low_risk(self, planner):
        plan = planner.plan(_intent("list_directory"))
        assert plan.risk_level == RiskLevel.LOW

    def test_delete_file_is_high_risk(self, planner):
        plan = planner.plan(_intent("delete_file"))
        assert plan.risk_level == RiskLevel.HIGH

    def test_high_risk_sets_confirmation_required(self, planner):
        plan = planner.plan(_intent("delete_file"))
        assert plan.intent.requires_confirmation is True

    def test_low_confidence_escalates_risk(self, planner):
        # LOW risk + confidence < 0.5 → escalate to MEDIUM
        intent = _intent("list_directory", confidence=0.3)
        plan   = planner.plan(intent)
        assert plan.risk_level >= RiskLevel.MEDIUM


class TestArgumentNormalization:
    def test_directory_aliased_to_path(self, planner):
        intent = ParsedIntent(
            raw_input="list", action="list_directory",
            category=ActionCategory.FILESYSTEM, confidence=0.9,
            parameters={"directory": "/home/user"},
        )
        plan = planner.plan(intent)
        assert plan.args.get("path") == "/home/user"
        assert "directory" not in plan.args

    def test_cmd_aliased_to_command(self, planner):
        intent = ParsedIntent(
            raw_input="run cmd", action="run_shell_command",
            category=ActionCategory.SHELL, confidence=0.9,
            parameters={"cmd": "ls -la"},
        )
        plan = planner.plan(intent)
        assert plan.args.get("command") == "ls -la"

    def test_recipient_aliased_to_to(self, planner):
        intent = ParsedIntent(
            raw_input="send email", action="send_email",
            category=ActionCategory.MICROSOFT, confidence=0.9,
            parameters={"recipient": "a@b.com"},
        )
        plan = planner.plan(intent)
        assert plan.args.get("to") == "a@b.com"

    def test_raw_command_aliased_to_command(self, planner):
        intent = ParsedIntent(
            raw_input="run ipconfig", action="run_shell_command",
            category=ActionCategory.SHELL, confidence=0.9,
            parameters={"raw_command": "ipconfig"},
        )
        plan = planner.plan(intent)
        assert plan.args.get("command") == "ipconfig"


class TestFallbackMapping:
    def test_unknown_action_gets_fallback(self, planner):
        intent = _intent("totally_unknown_action_xyz")
        plan   = planner.plan(intent)
        assert plan.capability is not None
        assert plan.method is not None

    def test_unknown_microsoft_category_maps_to_microsoft(self, planner):
        intent = _intent("some_ms_thing", ActionCategory.MICROSOFT)
        plan   = planner.plan(intent)
        assert plan.capability == "microsoft"


class TestILPClassification:
    def test_plan_has_execution_class(self, planner):
        plan = planner.plan(_intent("list_directory"))
        assert plan.execution_class in list(ExecutionClass)

    def test_plan_has_estimated_duration(self, planner):
        plan = planner.plan(_intent("list_directory"))
        assert plan.estimated_duration_seconds > 0

    def test_action_map_has_all_expected_actions(self):
        required = [
            "list_directory", "delete_file", "kill_process",
            "run_shell_command", "schedule_task",
            "send_email", "create_calendar_event", "send_teams_message",
        ]
        for action in required:
            assert action in ACTION_MAP, f"ACTION_MAP missing: {action}"
