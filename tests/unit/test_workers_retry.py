"""Tests for Celery worker retry configuration and task structure."""

from __future__ import annotations
import pytest


class TestCeleryAppConfig:
    def test_celery_app_has_broker_url(self):
        from neuroshell.workers.celery_app import celery_app
        assert celery_app.conf.broker_url is not None

    def test_beat_schedule_includes_reminder_check(self):
        from neuroshell.workers.celery_app import celery_app
        schedule = celery_app.conf.beat_schedule
        assert "check-reminders" in schedule

    def test_task_serializer_is_json(self):
        from neuroshell.workers.celery_app import celery_app
        assert celery_app.conf.task_serializer == "json"

    def test_timezone_is_utc(self):
        from neuroshell.workers.celery_app import celery_app
        assert celery_app.conf.timezone == "UTC"


class TestExecutionTasks:
    def test_run_background_execution_is_registered(self):
        from neuroshell.workers.execution_tasks import run_background_execution
        assert callable(run_background_execution)

    def test_run_shell_async_is_registered(self):
        from neuroshell.workers.execution_tasks import run_shell_async
        assert callable(run_shell_async)

    def test_execution_task_has_retry_config(self):
        from neuroshell.workers.execution_tasks import run_background_execution
        assert run_background_execution.max_retries == 2


class TestReminderTasks:
    def test_check_due_reminders_is_registered(self):
        from neuroshell.workers.reminder_tasks import check_due_reminders
        assert callable(check_due_reminders)
