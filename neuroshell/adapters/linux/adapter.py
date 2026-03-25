"""Linux platform adapter."""

from __future__ import annotations

import grp
import os
import pwd
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil

from neuroshell.adapters.base import PlatformAdapter
from neuroshell.core.models import FileEntry, ProcessInfo, ScheduledTask, ShellResult


class LinuxAdapter(PlatformAdapter):
    """Linux support: bash, cron, systemd, desktop notifications."""

    def get_platform_name(self) -> str:
        return "linux"

    def get_platform_version(self) -> str:
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
        except Exception:
            pass
        import platform
        return platform.version()

    def get_home_directory(self) -> str:
        return str(Path.home())

    def get_temp_directory(self) -> str:
        return tempfile.gettempdir()

    def get_shell_executable(self) -> str:
        for shell in ("/bin/bash", "/bin/sh", "/usr/bin/bash"):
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
        from neuroshell.adapters.linux.shell_bridge import LinuxShellBridge
        return LinuxShellBridge(self.get_shell_executable()).run(
            command, cwd=cwd, timeout=timeout, env=env
        )

    # ── File System ───────────────────────────────────────────────────────────

    def list_directory(self, path: str) -> List[FileEntry]:
        resolved = Path(path).expanduser().resolve()
        entries: List[FileEntry] = []
        for item in sorted(resolved.iterdir()):
            try:
                stat = item.stat()
                import stat as stat_module
                perms = oct(stat.st_mode)[-3:]
                entries.append(FileEntry(
                    name=item.name,
                    path=str(item),
                    is_dir=item.is_dir(),
                    size_bytes=stat.st_size if item.is_file() else 0,
                    permissions=perms,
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

    # ── Scheduler (cron) ─────────────────────────────────────────────────────

    def schedule_task(self, task: ScheduledTask) -> Dict[str, Any]:
        from neuroshell.adapters.linux.cron import CronScheduler
        return CronScheduler().add_job(task)

    def list_scheduled_tasks(self) -> List[Dict[str, Any]]:
        from neuroshell.adapters.linux.cron import CronScheduler
        return CronScheduler().list_jobs()

    def cancel_scheduled_task(self, task_id: str) -> bool:
        from neuroshell.adapters.linux.cron import CronScheduler
        return CronScheduler().remove_job(task_id)

    # ── Notifications ─────────────────────────────────────────────────────────

    def send_notification(self, title: str, message: str, urgency: str = "normal") -> bool:
        for tool in ("notify-send", "zenity"):
            if shutil.which(tool):
                if tool == "notify-send":
                    subprocess.run(
                        ["notify-send", f"--urgency={urgency}", title, message],
                        check=False
                    )
                else:
                    subprocess.run(
                        ["zenity", "--notification", f"--text={title}: {message}"],
                        check=False
                    )
                return True
        return False

    # ── Permissions ───────────────────────────────────────────────────────────

    def check_permissions(self) -> Dict[str, Any]:
        return {
            "platform": "linux",
            "admin": self.is_admin(),
            "shell": self.get_shell_executable(),
            "can_schedule": bool(shutil.which("crontab")),
            "can_notify": bool(shutil.which("notify-send")),
            "can_write_home": os.access(self.get_home_directory(), os.W_OK),
            "systemd": bool(shutil.which("systemctl")),
        }

    def is_admin(self) -> bool:
        return os.getuid() == 0
