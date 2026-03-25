"""macOS launchd scheduler integration."""

from __future__ import annotations

import os
import plistlib
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from neuroshell.core.models import ScheduledTask

LAUNCH_AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"
LABEL_PREFIX = "io.neuroshell."


class LaunchdScheduler:
    def create_agent(self, task: ScheduledTask) -> Dict[str, Any]:
        LAUNCH_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
        label = f"{LABEL_PREFIX}{task.name}"
        plist_path = LAUNCH_AGENTS_DIR / f"{label}.plist"

        start_interval = self._iso_to_start_interval(task.when_iso)

        plist_data: Dict[str, Any] = {
            "Label": label,
            "ProgramArguments": ["/bin/zsh", "-c", task.command],
            "RunAtLoad": False,
        }
        if isinstance(start_interval, dict):
            plist_data["StartCalendarInterval"] = start_interval
        else:
            plist_data["StartInterval"] = start_interval

        with open(plist_path, "wb") as f:
            plistlib.dump(plist_data, f)

        result = subprocess.run(
            ["launchctl", "load", str(plist_path)],
            capture_output=True, text=True
        )
        return {
            "success": result.returncode == 0,
            "label": label,
            "plist_path": str(plist_path),
        }

    def list_agents(self) -> List[Dict[str, Any]]:
        agents = []
        result = subprocess.run(
            ["launchctl", "list"], capture_output=True, text=True
        )
        for line in result.stdout.splitlines():
            if LABEL_PREFIX in line:
                parts = line.split()
                agents.append({
                    "pid": parts[0],
                    "status": parts[1],
                    "label": parts[2] if len(parts) > 2 else "",
                })
        return agents

    def remove_agent(self, task_id: str) -> bool:
        label = f"{LABEL_PREFIX}{task_id}"
        plist_path = LAUNCH_AGENTS_DIR / f"{label}.plist"
        subprocess.run(["launchctl", "unload", str(plist_path)], capture_output=True)
        if plist_path.exists():
            plist_path.unlink()
        return True

    def _iso_to_start_interval(self, when: str) -> Any:
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(when)
            return {"Hour": dt.hour, "Minute": dt.minute}
        except ValueError:
            return 3600  # default: every hour
