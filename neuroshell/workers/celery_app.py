"""Celery application setup."""

from __future__ import annotations

from celery import Celery

from neuroshell.core.config import get_settings

_settings = get_settings()

celery_app = Celery(
    "neuroshell",
    broker=_settings.celery_broker_url,
    backend=_settings.celery_result_backend,
    include=[
        "neuroshell.workers.reminder_tasks",
        "neuroshell.workers.execution_tasks",
        "neuroshell.workers.retry_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        # Check for due reminders every minute
        "check-reminders": {
            "task":     "neuroshell.workers.reminder_tasks.check_due_reminders",
            "schedule": 60.0,
        },
    },
)

# Register retry and maintenance tasks
celery_app.conf.beat_schedule.update({
    "cleanup-expired-tokens": {
        "task":     "neuroshell.workers.retry_tasks.cleanup_expired_tokens",
        "schedule": 3600.0,    # every hour
    },
    "reset-monthly-usage": {
        "task":     "neuroshell.workers.retry_tasks.reset_monthly_usage",
        "schedule": 86400.0 * 30,  # every 30 days (approximate)
    },
})
