"""Unit tests for the FallbackParser (no API key required)."""

import pytest
from neuroshell.core.enums import ActionCategory
from neuroshell.pipeline.parser import FallbackParser


@pytest.fixture
def parser():
    return FallbackParser()


def test_list_directory_intent(parser):
    intent = parser.parse("show files in downloads")
    assert intent.action == "list_directory"
    assert intent.category == ActionCategory.FILESYSTEM
    assert intent.requires_confirmation is False


def test_list_processes_intent(parser):
    intent = parser.parse("list all running processes")
    assert intent.action == "list_processes"
    assert intent.category == ActionCategory.PROCESS


def test_kill_process_intent(parser):
    intent = parser.parse("kill process 1234")
    assert intent.action == "kill_process"
    assert intent.requires_confirmation is True  # HIGH risk


def test_reminder_intent(parser):
    intent = parser.parse("remind me tomorrow at 9am")
    assert intent.action == "schedule_task"
    assert intent.category == ActionCategory.SCHEDULER


def test_shell_command_intent(parser):
    intent = parser.parse("run ipconfig")
    assert intent.action == "run_shell_command"
    assert intent.category == ActionCategory.SHELL


def test_unknown_intent(parser):
    intent = parser.parse("xyzzy frob the quux")
    assert intent.action == "unknown"
    assert intent.confidence < 0.5


def test_delete_requires_confirmation(parser):
    intent = parser.parse("delete all temp files")
    assert intent.requires_confirmation is True


def test_raw_input_preserved(parser):
    raw = "show me the current directory listing"
    intent = parser.parse(raw)
    assert intent.raw_input == raw
