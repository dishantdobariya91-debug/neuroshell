"""Windows platform adapter."""

from __future__ import annotations

import ctypes
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil

from neuroshell.adapters.base import PlatformAdapter
from neuroshell.core.models import FileEntry, ProcessInfo, ScheduledTask, ShellResult


class WindowsAdapter(PlatformAdapter):
    """Full Windows support: PowerShell, Task Scheduler, services, registry."""

    def get_platform_name(self) -> str:
        return "windows"

    def get_platform_version(self) -> str:
        import platform
        return platform.version()

    def get_home_directory(self) -> str:
        return str(Path.home())

    def get_temp_directory(self) -> str:
        return tempfile.gettempdir()

    def get_shell_executable(self) -> str:
        # Prefer PowerShell Core (pwsh) over legacy powershell.exe
        for exe in ("pwsh.exe", "powershell.exe"):
            result = subprocess.run(
                ["where", exe], capture_output=True, text=True
            )
            if result.returncode == 0:
                return result.stdout.strip().splitlines()[0]
        return "cmd.exe"

    # ── Shell ─────────────────────────────────────────────────────────────────

    def run_shell_command(
        self,
        command: str,
        cwd: str | None = None,
        timeout: int = 30,
        env: Dict[str, str] | None = None,
    ) -> ShellResult:
        from neuroshell.adapters.windows.powershell_bridge import PowerShellBridge
        bridge = PowerShellBridge()
        return bridge.run(command, cwd=cwd, timeout=timeout, env=env)

    # ── File System ───────────────────────────────────────────────────────────

    def list_directory(self, path: str) -> List[FileEntry]:
        resolved = Path(path).expanduser().resolve()
        entries: List[FileEntry] = []
        for item in sorted(resolved.iterdir()):
            try:
                stat = item.stat()
                entries.append(FileEntry(
                    name=item.name,
                    path=str(item),
                    is_dir=item.is_dir(),
                    size_bytes=stat.st_size if item.is_file() else 0,
                    modified_at=None,
                    permissions="",
                ))
            except PermissionError:
                pass
        return entries

    def read_file(self, path: str, max_bytes: int = 1_048_576) -> str:
        with open(self.normalize_path(path), "r", encoding="utf-8", errors="replace") as f:
            return f.read(max_bytes)

    def write_file(self, path: str, content: str) -> bool:
        with open(self.normalize_path(path), "w", encoding="utf-8") as f:
            f.write(content)
        return True

    def delete_path(self, path: str) -> bool:
        import shutil
        p = Path(self.normalize_path(path))
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        return True

    def path_exists(self, path: str) -> bool:
        return Path(self.normalize_path(path)).exists()

    def normalize_path(self, path: str) -> str:
        return str(Path(path).expanduser().resolve())

    # ── Processes ─────────────────────────────────────────────────────────────

    def list_processes(self) -> List[ProcessInfo]:
        results: List[ProcessInfo] = []
        for proc in psutil.process_iter(
            ["pid", "name", "status", "cpu_percent", "memory_info", "username", "cmdline"]
        ):
            try:
                mem = proc.info["memory_info"]
                results.append(ProcessInfo(
                    pid=proc.info["pid"],
                    name=proc.info["name"] or "",
                    status=proc.info["status"] or "unknown",
                    cpu_percent=proc.info["cpu_percent"] or 0.0,
                    memory_mb=round((mem.rss / 1_048_576) if mem else 0, 2),
                    username=proc.info["username"],
                    cmdline=proc.info["cmdline"] or [],
                ))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return results

    def kill_process(self, pid: int, force: bool = False) -> bool:
        try:
            proc = psutil.Process(pid)
            if force:
                proc.kill()
            else:
                proc.terminate()
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False

    def start_process(self, command: str, detach: bool = False) -> Dict[str, Any]:
        flags = subprocess.CREATE_NEW_CONSOLE if detach else 0
        proc = subprocess.Popen(
            command, shell=True, creationflags=flags
        )
        return {"pid": proc.pid, "command": command}

    # ── Scheduler (Windows Task Scheduler) ───────────────────────────────────

    def schedule_task(self, task: ScheduledTask) -> Dict[str, Any]:
        from neuroshell.adapters.windows.scheduler import WindowsScheduler
        return WindowsScheduler().create_task(task)

    def list_scheduled_tasks(self) -> List[Dict[str, Any]]:
        from neuroshell.adapters.windows.scheduler import WindowsScheduler
        return WindowsScheduler().list_tasks()

    def cancel_scheduled_task(self, task_id: str) -> bool:
        from neuroshell.adapters.windows.scheduler import WindowsScheduler
        return WindowsScheduler().delete_task(task_id)

    # ── Notifications ─────────────────────────────────────────────────────────

    def send_notification(self, title: str, message: str, urgency: str = "normal") -> bool:
        """Use PowerShell BurntToast or fallback to msg.exe."""
        ps_script = f"""
        $params = @{{
            Title = '{title}'
            Text  = '{message}'
        }}
        try {{
            Import-Module BurntToast -ErrorAction Stop
            New-BurntToastNotification @params
        }} catch {{
            Add-Type -AssemblyName System.Windows.Forms
            $notify = New-Object System.Windows.Forms.NotifyIcon
            $notify.Icon = [System.Drawing.SystemIcons]::Information
            $notify.Visible = $true
            $notify.ShowBalloonTip(5000, '{title}', '{message}', 'None')
        }}
        """
        result = self.run_shell_command(ps_script, timeout=10)
        return result.success

    # ── Permissions ───────────────────────────────────────────────────────────

    def check_permissions(self) -> Dict[str, Any]:
        return {
            "platform": "windows",
            "admin": self.is_admin(),
            "shell": self.get_shell_executable(),
            "can_schedule": True,
            "can_notify": True,
            "can_write_home": os.access(self.get_home_directory(), os.W_OK),
        }

    def is_admin(self) -> bool:
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
