"""Linux cron scheduler integration."""

from __future__ import annotations

import subprocess
from typing import Any, Dict, List

from neuroshell.core.models import ScheduledTask

NEUROSHELL_TAG = "# neuroshell"


class CronScheduler:
    """Manage cron jobs for NeuroShell tasks."""

    def add_job(self, task: ScheduledTask) -> Dict[str, Any]:
        cron_expr = self._iso_to_cron(task.when_iso)
        line = f"{cron_expr} {task.command} {NEUROSHELL_TAG}:{task.name}\n"

        current = self._get_crontab()
        updated = current + line

        result = self._set_crontab(updated)
        return {
            "success": result,
            "task_name": task.name,
            "cron_expr": cron_expr,
        }

    def list_jobs(self) -> List[Dict[str, Any]]:
        lines = self._get_crontab().splitlines()
        jobs = []
        for line in lines:
            if NEUROSHELL_TAG in line:
                parts = line.split(NEUROSHELL_TAG + ":", 1)
                name = parts[1].strip() if len(parts) > 1 else "unknown"
                jobs.append({"line": line, "name": name})
        return jobs

    def remove_job(self, task_id: str) -> bool:
        current = self._get_crontab()
        tag = f"{NEUROSHELL_TAG}:{task_id}"
        lines = [l for l in current.splitlines() if tag not in l]
        return self._set_crontab("\n".join(lines) + "\n")

    def _get_crontab(self) -> str:
        result = subprocess.run(
            ["crontab", "-l"], capture_output=True, text=True
        )
        return result.stdout if result.returncode == 0 else ""

    def _set_crontab(self, content: str) -> bool:
        proc = subprocess.run(
            ["crontab", "-"], input=content, capture_output=True, text=True
        )
        return proc.returncode == 0

    def _iso_to_cron(self, iso_or_cron: str) -> str:
        """Convert ISO datetime to cron expression, or pass through if already cron."""
        if len(iso_or_cron.split()) == 5:
            return iso_or_cron  # already a cron expression
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(iso_or_cron)
            return f"{dt.minute} {dt.hour} {dt.day} {dt.month} *"
        except ValueError:
            return "0 9 * * *"  # fallback: 9am daily
