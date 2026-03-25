"""Windows Registry read access via PowerShell (no pywin32 required)."""

from __future__ import annotations

import subprocess
from typing import Any, Dict, Optional


class WindowsRegistry:
    """
    Safe, read-only Windows registry access via PowerShell.

    Write operations are intentionally blocked — they require
    explicit CRITICAL risk approval through the PBAC/NeuroPause pipeline.
    """

    def read_value(self, hive: str, key: str, value_name: str) -> Optional[str]:
        """
        Read a single registry value.

        Example:
            read_value("HKLM", r"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", "ProductName")
        """
        ps_script = f"""
        try {{
            $val = Get-ItemPropertyValue -Path '{hive}:\\{key}' -Name '{value_name}' -ErrorAction Stop
            Write-Output $val
        }} catch {{
            Write-Output ""
        }}
        """
        result = self._run_ps(ps_script)
        return result.strip() if result else None

    def read_key(self, hive: str, key: str) -> Dict[str, Any]:
        """Read all values in a registry key."""
        ps_script = f"""
        try {{
            $props = Get-ItemProperty -Path '{hive}:\\{key}' -ErrorAction Stop
            $props.PSObject.Properties |
                Where-Object {{ $_.Name -notmatch '^PS' }} |
                ForEach-Object {{ "$($_.Name)=$($_.Value)" }}
        }} catch {{
            Write-Output ""
        }}
        """
        output = self._run_ps(ps_script)
        result: Dict[str, Any] = {}
        for line in output.strip().splitlines():
            if "=" in line:
                k, _, v = line.partition("=")
                result[k.strip()] = v.strip()
        return result

    def key_exists(self, hive: str, key: str) -> bool:
        ps_script = f"""
        if (Test-Path '{hive}:\\{key}') {{ Write-Output 'true' }}
        else {{ Write-Output 'false' }}
        """
        return self._run_ps(ps_script).strip().lower() == "true"

    def get_windows_version(self) -> Dict[str, str]:
        """Return structured Windows version info from registry."""
        return {
            "product_name": self.read_value(
                "HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "ProductName"
            ) or "Unknown",
            "build":        self.read_value(
                "HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuild"
            ) or "Unknown",
            "display_version": self.read_value(
                "HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "DisplayVersion"
            ) or "",
        }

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
