"""Tests for parser retry logic, smarter fallback, and extraction helpers."""

from __future__ import annotations

import pytest
from neuroshell.pipeline.parser import (
    FallbackParser, _extract_email, _extract_path,
    _extract_pid, _extract_time,
)
from neuroshell.core.enums import ActionCategory, RiskLevel


@pytest.fixture
def parser():
    return FallbackParser()


class TestFallbackRuleOrdering:
    """Most-specific rules should fire before generic ones."""

    def test_processes_wins_over_list(self, parser):
        intent = parser.parse("list running processes")
        assert intent.action == "list_processes"
        assert intent.category == ActionCategory.PROCESS

    def test_kill_process_wins_over_delete(self, parser):
        intent = parser.parse("kill process 1234")
        assert intent.action == "kill_process"

    def test_delete_file_wins_over_list(self, parser):
        intent = parser.parse("delete all temp files")
        assert intent.action == "delete_file"
        assert intent.requires_confirmation is True

    def test_microsoft_email_detected(self, parser):
        intent = parser.parse("send email to boss@company.com subject Weekly Update")
        assert intent.action == "send_email"
        assert intent.category == ActionCategory.MICROSOFT

    def test_send_outlook_detected(self, parser):
        intent = parser.parse("send outlook email to team@corp.com")
        assert intent.action == "send_email"
        assert intent.category == ActionCategory.MICROSOFT

    def test_calendar_event_detected(self, parser):
        intent = parser.parse("create calendar event for tomorrow")
        assert intent.action == "create_calendar_event"
        assert intent.category == ActionCategory.MICROSOFT

    def test_teams_message_detected(self, parser):
        intent = parser.parse("send teams message to channel")
        assert intent.action == "send_teams_message"
        assert intent.category == ActionCategory.MICROSOFT

    def test_reminder_detected(self, parser):
        intent = parser.parse("remind me tomorrow at 9am")
        assert intent.action == "schedule_task"
        assert intent.category == ActionCategory.SCHEDULER

    def test_shell_run_detected(self, parser):
        intent = parser.parse("run ipconfig")
        assert intent.action == "run_shell_command"
        assert intent.category == ActionCategory.SHELL

    def test_list_files_detected(self, parser):
        intent = parser.parse("show files in downloads folder")
        assert intent.action == "list_directory"
        assert intent.category == ActionCategory.FILESYSTEM

    def test_notification_detected(self, parser):
        intent = parser.parse("send notification hello world")
        assert intent.action == "send_notification"
        assert intent.category == ActionCategory.NOTIFICATION


class TestHighRiskRequiresConfirmation:
    def test_kill_requires_confirmation(self, parser):
        intent = parser.parse("kill process 999")
        assert intent.requires_confirmation is True

    def test_delete_requires_confirmation(self, parser):
        intent = parser.parse("delete all logs")
        assert intent.requires_confirmation is True

    def test_list_does_not_require_confirmation(self, parser):
        intent = parser.parse("list files")
        assert intent.requires_confirmation is False

    def test_email_does_not_require_confirmation(self, parser):
        intent = parser.parse("send email to test@test.com")
        assert intent.requires_confirmation is False


class TestConfidenceScores:
    def test_known_action_has_reasonable_confidence(self, parser):
        intent = parser.parse("list files")
        assert intent.confidence >= 0.5

    def test_unknown_has_low_confidence(self, parser):
        intent = parser.parse("xyzzy frob the quux blargh")
        assert intent.confidence < 0.3


class TestExtractionHelpers:
    def test_extract_email(self):
        assert _extract_email("send email to boss@company.com now") == "boss@company.com"
        assert _extract_email("no email here") == ""

    def test_extract_path_quoted(self):
        assert _extract_path('list files in "/home/user/docs"') == "/home/user/docs"

    def test_extract_path_keyword(self):
        result = _extract_path("list files in downloads")
        assert "downloads" in result or result == ""

    def test_extract_pid(self):
        assert _extract_pid("kill process 12345") == "12345"
        assert _extract_pid("kill that process") == ""

    def test_extract_time_tomorrow(self):
        result = _extract_time("remind me tomorrow at 9am")
        assert "tomorrow" in result.lower()

    def test_extract_time_in_hours(self):
        result = _extract_time("remind me in 2 hours")
        assert "in 2 hour" in result.lower()

    def test_extract_time_no_time(self):
        result = _extract_time("list all files")
        assert result == ""
