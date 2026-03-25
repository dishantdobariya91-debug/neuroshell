"""macOS platform adapter."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil

from neuroshell.adapters.base import PlatformAdapter
from neuroshell.core.models import FileEntry, ProcessInfo, ScheduledTask, ShellResult


class MacOSAdapter(PlatformAdapter):
    """macOS support: zsh/bash, launchd, osascript notifications."""

    def get_platform_name(self) -> str:
        return "macos"

    def get_platform_version(self) -> str:
        result = subprocess.run(
            ["sw_vers", "-productVersion"], capture_output=True, text=True
        )
        return result.stdout.strip() if result.returncode == 0 else "unknown"

    def get_home_directory(self) -> str:
        return str(Path.home())

    def get_temp_directory(self) -> str:
        return tempfile.gettempdir()

    def get_shell_executable(self) -> str:
        for shell in ("/bin/zsh", "/bin/bash"):
            if os.path.exists(shell):
                return shell
        return "/bin/sh"

    # ── Shell ─────────────────────────────────────────────────────────────────

    def run_shell_command(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout: int = 30,
        env: Optional[Dict[str, str]] = None,
    ) -> ShellResult:
        from neuroshell.adapters.macos.shell_bridge import MacOSShellBridge
        return MacOSShellBridge(self.get_shell_executable()).run(
            command, cwd=cwd, timeout=timeout, env=env
        )

    # ── File System ───────────────────────────────────────────────────────────

    def list_directory(self, path: str) -> List[FileEntry]:
        resolved = Path(path).expanduser().resolve()
        entries: List[FileEntry] = []
        for item in sorted(resolved.iterdir()):
            if item.name.startswith(".DS_Store"):
                continue
            try:
                stat = item.stat()
                entries.append(FileEntry(
                    name=item.name,
                    path=str(item),
                    is_dir=item.is_dir(),
                    size_bytes=stat.st_size if item.is_file() else 0,
                    permissions=oct(stat.st_mode)[-3:],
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
        p = Path(self.normalize_path(path))
        shutil.rmtree(p) if p.is_dir() else p.unlink()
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
            proc.kill() if force else proc.terminate()
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False

    def start_process(self, command: str, detach: bool = False) -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {"shell": True}
        if detach:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(command, **kwargs)
        return {"pid": proc.pid, "command": command}

    # ── Scheduler (launchd) ───────────────────────────────────────────────────

    def schedule_task(self, task: ScheduledTask) -> Dict[str, Any]:
        from neuroshell.adapters.macos.launchd import LaunchdScheduler
        return LaunchdScheduler().create_agent(task)

    def list_scheduled_tasks(self) -> List[Dict[str, Any]]:
        from neuroshell.adapters.macos.launchd import LaunchdScheduler
        return LaunchdScheduler().list_agents()

    def cancel_scheduled_task(self, task_id: str) -> bool:
        from neuroshell.adapters.macos.launchd import LaunchdScheduler
        return LaunchdScheduler().remove_agent(task_id)

    # ── Notifications ─────────────────────────────────────────────────────────

    def send_notification(self, title: str, message: str, urgency: str = "normal") -> bool:
        script = f'display notification "{message}" with title "{title}"'
        result = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True
        )
        return result.returncode == 0

    # ── Permissions ───────────────────────────────────────────────────────────

    def check_permissions(self) -> Dict[str, Any]:
        return {
            "platform": "macos",
            "admin": self.is_admin(),
            "shell": self.get_shell_executable(),
            "can_schedule": True,
            "can_notify": bool(shutil.which("osascript")),
            "can_write_home": os.access(self.get_home_directory(), os.W_OK),
        }

    def is_admin(self) -> bool:
        return os.getuid() == 0
