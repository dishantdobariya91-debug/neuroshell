"""Linux systemd integration for service management."""

from __future__ import annotations

import subprocess
from typing import Any, Dict, List


class SystemdManager:
    """Interact with systemd for service management."""

    def list_services(self, pattern: str = "*") -> List[Dict[str, Any]]:
        result = subprocess.run(
            ["systemctl", "list-units", "--type=service",
             "--no-pager", "--no-legend", "--all"],
            capture_output=True, text=True
        )
        services = []
        for line in result.stdout.strip().splitlines():
            parts = line.split(None, 4)
            if len(parts) >= 4:
                services.append({
                    "unit": parts[0],
                    "load": parts[1],
                    "active": parts[2],
                    "sub": parts[3],
                    "description": parts[4] if len(parts) > 4 else "",
                })
        return services

    def start_service(self, name: str) -> bool:
        return self._run_systemctl("start", name)

    def stop_service(self, name: str) -> bool:
        return self._run_systemctl("stop", name)

    def restart_service(self, name: str) -> bool:
        return self._run_systemctl("restart", name)

    def status(self, name: str) -> Dict[str, Any]:
        result = subprocess.run(
            ["systemctl", "status", name, "--no-pager"],
            capture_output=True, text=True
        )
        return {
            "name": name,
            "active": result.returncode == 0,
            "output": result.stdout,
        }

    def create_user_service(self, name: str, exec_start: str, description: str = "") -> bool:
        """Create a user-level systemd service unit file."""
        import os
        unit_dir = os.path.expanduser("~/.config/systemd/user")
        os.makedirs(unit_dir, exist_ok=True)

        unit_content = f"""[Unit]
Description={description or name}

[Service]
ExecStart={exec_start}
Restart=on-failure

[Install]
WantedBy=default.target
"""
        unit_path = os.path.join(unit_dir, f"neuroshell-{name}.service")
        with open(unit_path, "w") as f:
            f.write(unit_content)

        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        return True

    def _run_systemctl(self, action: str, unit: str) -> bool:
        result = subprocess.run(
            ["systemctl", action, unit],
            capture_output=True, text=True
        )
        return result.returncode == 0
