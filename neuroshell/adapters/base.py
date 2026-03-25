"""Abstract base class that all platform adapters must implement."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List

from neuroshell.core.models import (
    FileEntry,
    ProcessInfo,
    ScheduledTask,
    ShellResult,
)


class PlatformAdapter(ABC):
    """
    The single contract all OS adapters must satisfy.

    RULE: The pipeline NEVER does 'if platform == Windows'.
    It always calls these methods and lets the adapter do OS-specific work.
    """

    # ── Identity ─────────────────────────────────────────────────────────────

    @abstractmethod
    def get_platform_name(self) -> str:
        """Return the platform name: 'windows', 'linux', 'macos'."""

    @abstractmethod
    def get_platform_version(self) -> str:
        """Return the OS version string."""

    @abstractmethod
    def get_home_directory(self) -> str:
        """Return the current user's home directory."""

    @abstractmethod
    def get_temp_directory(self) -> str:
        """Return the system temp directory."""

    # ── Shell ─────────────────────────────────────────────────────────────────

    @abstractmethod
    def run_shell_command(
        self,
        command: str,
        cwd: str | None = None,
        timeout: int = 30,
        env: Dict[str, str] | None = None,
    ) -> ShellResult:
        """Run a shell command and return its output."""

    @abstractmethod
    def get_shell_executable(self) -> str:
        """Return the default shell executable path."""

    # ── File System ───────────────────────────────────────────────────────────

    @abstractmethod
    def list_directory(self, path: str) -> List[FileEntry]:
        """List directory contents."""

    @abstractmethod
    def read_file(self, path: str, max_bytes: int = 1_048_576) -> str:
        """Read and return file contents (up to max_bytes)."""

    @abstractmethod
    def write_file(self, path: str, content: str) -> bool:
        """Write content to a file."""

    @abstractmethod
    def delete_path(self, path: str) -> bool:
        """Delete a file or directory."""

    @abstractmethod
    def path_exists(self, path: str) -> bool:
        """Return True if path exists."""

    @abstractmethod
    def normalize_path(self, path: str) -> str:
        """Return OS-normalized absolute path."""

    # ── Processes ─────────────────────────────────────────────────────────────

    @abstractmethod
    def list_processes(self) -> List[ProcessInfo]:
        """Return running processes."""

    @abstractmethod
    def kill_process(self, pid: int, force: bool = False) -> bool:
        """Terminate a process by PID."""

    @abstractmethod
    def start_process(self, command: str, detach: bool = False) -> Dict[str, Any]:
        """Start a process and return its info."""

    # ── Scheduler ─────────────────────────────────────────────────────────────

    @abstractmethod
    def schedule_task(self, task: ScheduledTask) -> Dict[str, Any]:
        """Schedule a task using OS-native scheduling."""

    @abstractmethod
    def list_scheduled_tasks(self) -> List[Dict[str, Any]]:
        """List existing scheduled tasks."""

    @abstractmethod
    def cancel_scheduled_task(self, task_id: str) -> bool:
        """Cancel a scheduled task."""

    # ── Notifications ─────────────────────────────────────────────────────────

    @abstractmethod
    def send_notification(self, title: str, message: str, urgency: str = "normal") -> bool:
        """Send a desktop notification."""

    # ── Permissions ───────────────────────────────────────────────────────────

    @abstractmethod
    def check_permissions(self) -> Dict[str, Any]:
        """Return a dict of capabilities and whether they are available."""

    @abstractmethod
    def is_admin(self) -> bool:
        """Return True if the process is running with elevated privileges."""
