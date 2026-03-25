"""Linux shell bridge — safe execution of bash/sh commands."""

from __future__ import annotations

import os
import subprocess
import time
from typing import Dict, Optional

from neuroshell.core.models import ShellResult

# Commands blocked at bridge level regardless of intent
BLOCKED_COMMANDS = {
    "mkfs", "dd if=/dev/zero", ":(){ :|:& };:", "rm -rf /",
    "chmod -R 777 /", "chown -R root /",
}


class LinuxShellBridge:
    def __init__(self, shell: str = "/bin/bash"):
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
                stderr=f"Command timed out after {timeout}s",
                exit_code=-1,
                duration_seconds=float(timeout),
            )

    def _check_blocked(self, command: str) -> None:
        lower = command.lower().strip()
        for blocked in BLOCKED_COMMANDS:
            if blocked in lower:
                raise PermissionError(
                    f"Shell command blocked by safety policy: matches '{blocked}'"
                )
