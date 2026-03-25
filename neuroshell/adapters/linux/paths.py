"""Linux path helpers."""
from __future__ import annotations
import os
from pathlib import Path
from typing import Dict


class LinuxPaths:
    KNOWN_DIRS: Dict[str, str] = {
        "home":      str(Path.home()),
        "desktop":   str(Path.home() / "Desktop"),
        "documents": str(Path.home() / "Documents"),
        "downloads": str(Path.home() / "Downloads"),
        "tmp":       "/tmp",
        "var":       "/var",
        "etc":       "/etc",
        "usr":       "/usr",
    }

    @classmethod
    def resolve_alias(cls, alias: str) -> str:
        return cls.KNOWN_DIRS.get(alias.lower().strip(), alias)

    @classmethod
    def normalize(cls, path: str) -> str:
        return str(Path(cls.resolve_alias(path)).expanduser().resolve())
