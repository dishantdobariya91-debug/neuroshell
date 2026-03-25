"""Windows Task Scheduler integration via schtasks.exe."""

from __future__ import annotations

import subprocess
import xml.etree.ElementTree as ET
from typing import Any, Dict, List

from neuroshell.core.models import ScheduledTask

NEUROSHELL_TASK_PREFIX = "NeuroShell_"


class WindowsScheduler:
    """Create/list/delete tasks in Windows Task Scheduler."""

    def create_task(self, task: ScheduledTask) -> Dict[str, Any]:
        task_name = f"{NEUROSHELL_TASK_PREFIX}{task.name}"

        # Build an XML task definition
        xml_content = self._build_task_xml(task)
        xml_path = f"C:\\Windows\\Temp\\{task_name}.xml"

        with open(xml_path, "w", encoding="utf-16") as f:
            f.write(xml_content)

        result = subprocess.run(
            ["schtasks", "/create", "/tn", task_name, "/xml", xml_path, "/f"],
            capture_output=True, text=True
        )

        try:
            import os
            os.remove(xml_path)
        except Exception:
            pass

        return {
            "success": result.returncode == 0,
            "task_name": task_name,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

    def list_tasks(self) -> List[Dict[str, Any]]:
        result = subprocess.run(
            ["schtasks", "/query", "/fo", "CSV", "/nh"],
            capture_output=True, text=True
        )
        tasks = []
        for line in result.stdout.strip().splitlines():
            parts = [p.strip('"') for p in line.split('","')]
            if len(parts) >= 3 and NEUROSHELL_TASK_PREFIX in parts[0]:
                tasks.append({
                    "name": parts[0],
                    "next_run": parts[1],
                    "status": parts[2],
                })
        return tasks

    def delete_task(self, task_id: str) -> bool:
        task_name = task_id if task_id.startswith(NEUROSHELL_TASK_PREFIX) else f"{NEUROSHELL_TASK_PREFIX}{task_id}"
        result = subprocess.run(
            ["schtasks", "/delete", "/tn", task_name, "/f"],
            capture_output=True, text=True
        )
        return result.returncode == 0

    def _build_task_xml(self, task: ScheduledTask) -> str:
        """Generate a minimal Task Scheduler XML definition."""
        return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>NeuroShell scheduled task: {task.name}</Description>
  </RegistrationInfo>
  <Triggers>
    <TimeTrigger>
      <StartBoundary>{task.when_iso}</StartBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Actions Context="Author">
    <Exec>
      <Command>powershell.exe</Command>
      <Arguments>-NonInteractive -Command "{task.command}"</Arguments>
    </Exec>
  </Actions>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
</Task>"""
