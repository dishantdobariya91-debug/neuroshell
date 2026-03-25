"""Celery tasks for reminder checking and firing."""

from __future__ import annotations

from neuroshell.workers.celery_app import celery_app
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@celery_app.task(name="neuroshell.workers.reminder_tasks.check_due_reminders")
def check_due_reminders() -> dict:
    """
    Periodic task (runs every 60 s via beat).
    Finds reminders due in the next minute and fires notifications.
    """
    import asyncio
    from datetime import datetime, timezone, timedelta

    async def _run():
        from neuroshell.storage.repositories.reminders import ReminderRepository
        from neuroshell.adapters.factory import get_platform_adapter

        repo    = ReminderRepository()
        adapter = get_platform_adapter()
        now     = datetime.now(timezone.utc)
        window  = now + timedelta(seconds=90)

        reminders = await repo.find_all()
        fired_count = 0

        for reminder in reminders:
            if reminder.get("fired"):
                continue
            try:
                when = datetime.fromisoformat(reminder["when_iso"])
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                if now <= when <= window:
                    adapter.send_notification(
                        title="NeuroShell Reminder",
                        message=reminder["message"],
                    )
                    await repo.mark_fired(reminder["id"])
                    fired_count += 1
                    logger.info("reminder_fired", reminder_id=reminder["id"])
            except Exception as e:
                logger.warning("reminder_fire_error", error=str(e))

        return fired_count

    loop = asyncio.new_event_loop()
    try:
        fired = loop.run_until_complete(_run())
    finally:
        loop.close()

    return {"fired": fired}
