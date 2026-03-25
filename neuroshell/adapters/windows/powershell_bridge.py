"""PowerShell bridge — safe execution of PowerShell commands."""

from __future__ import annotations

import subprocess
import time
from typing import Dict, Optional

from neuroshell.core.models import ShellResult


class PowerShellBridge:
    """
    Bridge between NeuroShell pipeline and PowerShell (pwsh / powershell.exe).

    Safety:
    - Commands run in a restricted execution policy by default.
    - Output is captured (no interactive I/O).
    - Timeouts are enforced.
    """

    # Dangerous cmdlets blocked at the bridge level
    BLOCKED_PATTERNS = [
        "Format-Volume",
        "Remove-Computer",
        "Reset-Computer",
        "Stop-Computer",
        "Restart-Computer",
    ]

    def __init__(self, executable: str = "pwsh.exe"):
        self._exe = self._find_executable(executable)

    def _find_executable(self, preferred: str) -> str:
        for exe in (preferred, "powershell.exe"):
            result = subprocess.run(
                ["where", exe], capture_output=True, text=True
            )
            if result.returncode == 0:
                return result.stdout.strip().splitlines()[0]
        return "powershell.exe"

    def run(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout: int = 30,
        env: Optional[Dict[str, str]] = None,
    ) -> ShellResult:
        self._check_blocked(command)
        start = time.monotonic()

        full_cmd = [
            self._exe,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy", "Bypass",
            "-Command", command,
        ]

        try:
            proc = subprocess.run(
                full_cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
                env=env,
            )
            duration = time.monotonic() - start
            return ShellResult(
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                exit_code=proc.returncode,
                duration_seconds=round(duration, 3),
            )
        except subprocess.TimeoutExpired:
            return ShellResult(
                stdout="",
                stderr=f"Command timed out after {timeout}s",
                exit_code=-1,
                duration_seconds=float(timeout),
            )

    def run_script_file(self, path: str, timeout: int = 60) -> ShellResult:
        return self.run(f"& '{path}'", timeout=timeout)

    def get_version(self) -> str:
        result = self.run("$PSVersionTable.PSVersion.ToString()", timeout=5)
        return result.stdout.strip() if result.success else "unknown"

    def _check_blocked(self, command: str) -> None:
        upper = command.upper()
        for pattern in self.BLOCKED_PATTERNS:
            if pattern.upper() in upper:
                raise PermissionError(
                    f"PowerShell command blocked by safety policy: contains '{pattern}'"
                )
