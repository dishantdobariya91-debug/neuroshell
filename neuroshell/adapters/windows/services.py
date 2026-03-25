"""Windows Services management via sc.exe and PowerShell."""

from __future__ import annotations

import subprocess
from typing import Any, Dict, List, Optional


class WindowsServices:
    """Query and manage Windows services."""

    def list_services(self, filter_name: Optional[str] = None) -> List[Dict[str, Any]]:
        """List Windows services, optionally filtered by name substring."""
        ps_script = """
        Get-Service | Select-Object Name, DisplayName, Status, StartType |
        ConvertTo-Json -Compress
        """
        import json
        result = self._run_ps(ps_script)
        if not result:
            return []
        try:
            services = json.loads(result)
            if isinstance(services, dict):
                services = [services]  # single result
            if filter_name:
                lower = filter_name.lower()
                services = [s for s in services
                            if lower in s.get("Name", "").lower()
                            or lower in s.get("DisplayName", "").lower()]
            return services
        except json.JSONDecodeError:
            return []

    def get_service(self, name: str) -> Optional[Dict[str, Any]]:
        ps_script = f"""
        try {{
            $s = Get-Service -Name '{name}' -ErrorAction Stop
            $s | Select-Object Name, DisplayName, Status, StartType | ConvertTo-Json -Compress
        }} catch {{ Write-Output "" }}
        """
        import json
        result = self._run_ps(ps_script).strip()
        if not result:
            return None
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            return None

    def start_service(self, name: str) -> bool:
        result = subprocess.run(
            ["sc.exe", "start", name], capture_output=True, text=True
        )
        return result.returncode == 0

    def stop_service(self, name: str) -> bool:
        result = subprocess.run(
            ["sc.exe", "stop", name], capture_output=True, text=True
        )
        return result.returncode == 0

    def restart_service(self, name: str) -> bool:
        ps_script = f"Restart-Service -Name '{name}' -Force -ErrorAction SilentlyContinue"
        result = self._run_ps(ps_script, timeout=30)
        return True   # Best-effort

    def get_service_status(self, name: str) -> str:
        """Return service status string: Running | Stopped | StartPending | etc."""
        svc = self.get_service(name)
        if svc:
            status = svc.get("Status", 0)
            mapping = {1: "Stopped", 2: "StartPending", 3: "StopPending",
                       4: "Running", 5: "ContinuePending", 6: "PausePending",
                       7: "Paused"}
            return mapping.get(int(status), "Unknown")
        return "NotFound"

    def _run_ps(self, script: str, timeout: int = 10) -> str:
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-Command", script],
                capture_output=True, text=True, timeout=timeout
            )
            return result.stdout or ""
        except Exception:
            return ""
