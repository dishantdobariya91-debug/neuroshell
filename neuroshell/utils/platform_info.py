"""Platform information utilities for the doctor command."""

from __future__ import annotations

import platform
import shutil
import sys
from typing import Dict, Any


def get_full_platform_info() -> Dict[str, Any]:
    """Collect full system diagnostics for `neuro doctor`."""
    info: Dict[str, Any] = {
        "python": {
            "version": sys.version,
            "executable": sys.executable,
        },
        "os": {
            "system":   platform.system(),
            "release":  platform.release(),
            "version":  platform.version(),
            "machine":  platform.machine(),
            "node":     platform.node(),
        },
        "dependencies": _check_dependencies(),
        "tools": _check_tools(),
    }

    # Platform-specific extras
    system = platform.system().lower()
    if system == "windows":
        info["windows"] = _windows_info()
    elif system == "linux":
        info["linux"] = _linux_info()
    elif system == "darwin":
        info["macos"] = _macos_info()

    return info


def _check_dependencies() -> Dict[str, Any]:
    deps = {}
    for pkg in ["psutil", "anthropic", "fastapi", "celery", "sqlalchemy", "typer", "pydantic"]:
        try:
            mod = __import__(pkg)
            deps[pkg] = getattr(mod, "__version__", "installed")
        except ImportError:
            deps[pkg] = "MISSING"
    return deps


def _check_tools() -> Dict[str, bool]:
    tools = {}
    checks = {
        "windows": ["pwsh", "powershell", "schtasks"],
        "linux":   ["bash", "crontab", "notify-send", "systemctl"],
        "macos":   ["zsh", "launchctl", "osascript"],
        "common":  ["git", "python3", "pip"],
    }
    for group in checks.values():
        for tool in group:
            tools[tool] = bool(shutil.which(tool))
    return tools


def _windows_info() -> Dict[str, Any]:
    import subprocess
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"],
        capture_output=True, text=True
    )
    return {"powershell_version": ps.stdout.strip() if ps.returncode == 0 else "unavailable"}


def _linux_info() -> Dict[str, Any]:
    try:
        with open("/etc/os-release") as f:
            lines = dict(
                line.strip().split("=", 1)
                for line in f if "=" in line
            )
        return {"distro": lines.get("PRETTY_NAME", "").strip('"')}
    except Exception:
        return {}


def _macos_info() -> Dict[str, Any]:
    import subprocess
    r = subprocess.run(["sw_vers"], capture_output=True, text=True)
    return {"sw_vers": r.stdout.strip()}
