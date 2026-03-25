"""macOS shell bridge."""

from __future__ import annotations

import os
import subprocess
import time
from typing import Dict, Optional

from neuroshell.core.models import ShellResult

BLOCKED_COMMANDS = {"rm -rf /", "diskutil erasedisk", "sudo rm -rf /"}


class MacOSShellBridge:
    def __init__(self, shell: str = "/bin/zsh"):
        self._shell = shell

    def run(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout: int = 30,
        env: Optional[Dict[str, str]] = None,
    ) -> ShellResult:
        self._check_blocked(command)
        start = time.monotonic()
        merged_env = {**os.environ, **(env or {})}
        try:
            proc = subprocess.run(
                command,
                shell=True,
                executable=self._shell,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
                env=merged_env,
            )
            return ShellResult(
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                exit_code=proc.returncode,
                duration_seconds=round(time.monotonic() - start, 3),
            )
        except subprocess.TimeoutExpired:
            return ShellResult(
                stdout="",
                stderr=f"Timed out after {timeout}s",
                exit_code=-1,
                duration_seconds=float(timeout),
            )

    def _check_blocked(self, command: str) -> None:
        lower = command.lower().strip()
        for blocked in BLOCKED_COMMANDS:
            if blocked in lower:
                raise PermissionError(f"Blocked by safety policy: '{blocked}'")
