"""Windows path normalization and known-path helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict


class WindowsPaths:
    """Windows-specific path helpers."""

    KNOWN_DIRS: Dict[str, str] = {
        "desktop":    os.path.join(os.path.expanduser("~"), "Desktop"),
        "documents":  os.path.join(os.path.expanduser("~"), "Documents"),
        "downloads":  os.path.join(os.path.expanduser("~"), "Downloads"),
        "pictures":   os.path.join(os.path.expanduser("~"), "Pictures"),
        "music":      os.path.join(os.path.expanduser("~"), "Music"),
        "videos":     os.path.join(os.path.expanduser("~"), "Videos"),
        "appdata":    os.environ.get("APPDATA", ""),
        "localappdata": os.environ.get("LOCALAPPDATA", ""),
        "programfiles": os.environ.get("ProgramFiles", "C:\\Program Files"),
        "temp":       os.environ.get("TEMP", os.path.join(os.path.expanduser("~"), "AppData", "Local", "Temp")),
        "system32":   "C:\\Windows\\System32",
        "windir":     os.environ.get("WINDIR", "C:\\Windows"),
    }

    @classmethod
    def resolve_alias(cls, alias: str) -> str:
        """Resolve a friendly directory name to its Windows path."""
        return cls.KNOWN_DIRS.get(alias.lower().strip(), alias)

    @classmethod
    def normalize(cls, path: str) -> str:
        """Normalize a path string to absolute Windows form."""
        resolved = cls.resolve_alias(path)
        return str(Path(resolved).expanduser().resolve())

    @classmethod
    def is_system_path(cls, path: str) -> bool:
        """Return True if path is under a Windows system directory (extra caution)."""
        normalized = cls.normalize(path).lower()
        system_prefixes = [
            "c:\\windows", "c:\\program files", "c:\\program files (x86)"
        ]
        return any(normalized.startswith(p) for p in system_prefixes)
