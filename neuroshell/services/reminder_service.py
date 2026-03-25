"""Reminder service with retry on scheduling failure."""
from __future__ import annotations
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ScheduledTask
from neuroshell.utils.timeparse import parse_relative_time

logger = get_logger(__name__)
MAX_SCHEDULE_RETRIES = 3


class ReminderService:
    async def create_reminder(self, message: str, when_expression: str,
                               user_id: Optional[str] = None) -> Dict[str, Any]:
        when_dt = parse_relative_time(when_expression)
        if when_dt is None:
            return {"success": False, "error": f"Could not parse time: '{when_expression}'"}

        task = ScheduledTask(
            name=f"reminder_{int(when_dt.timestamp())}",
            command=self._build_notify_command(message),
            when_iso=when_dt.isoformat(),
        )

        # Retry scheduling up to 3 times (checklist: reminder retry on failure)
        last_error = None
        for attempt in range(1, MAX_SCHEDULE_RETRIES + 1):
            try:
                from neuroshell.adapters.factory import get_platform_adapter
                result = get_platform_adapter().schedule_task(task)
                if result.get("success", True):
                    break
            except Exception as e:
                last_error = e
                logger.warning("reminder_schedule_retry", attempt=attempt, error=str(e))
                if attempt < MAX_SCHEDULE_RETRIES:
                    await asyncio.sleep(1.0 * attempt)
                    continue
                return {"success": False, "error": f"Schedule failed after {MAX_SCHEDULE_RETRIES} attempts: {e}"}

        try:
            from neuroshell.storage.repositories.reminders import ReminderRepository
            await ReminderRepository().create({
                "task_id": task.id, "message": message,
                "when_iso": task.when_iso, "user_id": user_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
        except Exception as e:
            logger.warning("reminder_persist_failed", error=str(e))

        logger.info("reminder_created", message=message[:80], when=task.when_iso)
        return {"success": True, "task_id": task.id, "message": message, "when": task.when_iso}

    async def list_reminders(self, user_id: Optional[str] = None) -> list:
        try:
            from neuroshell.storage.repositories.reminders import ReminderRepository
            return await ReminderRepository().find_all(user_id=user_id)
        except Exception:
            return []

    def _build_notify_command(self, message: str) -> str:
        import platform
        system = platform.system().lower()
        safe_msg = message.replace("'", "\\'").replace('"', '\\"')
        if system == "windows":
            return (f'powershell -Command "Add-Type -AssemblyName System.Windows.Forms; '
                    f'$n=New-Object System.Windows.Forms.NotifyIcon; '
                    f'$n.Icon=[System.Drawing.SystemIcons]::Information; '
                    f'$n.Visible=$true; $n.ShowBalloonTip(5000,\'NeuroShell\',\'{safe_msg}\',\'None\')"')
        if system == "darwin":
            return f'osascript -e \'display notification "{safe_msg}" with title "NeuroShell Reminder"\''
        return f'notify-send "NeuroShell Reminder" "{safe_msg}"'
