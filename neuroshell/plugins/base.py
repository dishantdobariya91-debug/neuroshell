"""Base plugin interface and manifest model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class PluginManifest(BaseModel):
    name: str
    version: str
    description: str = ""
    platforms: List[str] = ["windows", "linux", "macos"]
    commands: List[str] = []
    permissions: List[str] = []
    requires_auth: bool = False
    enabled: bool = True


class BasePlugin(ABC):
    """
    All NeuroShell plugins must inherit from this class.

    Plugins register themselves with the PluginRegistry and handle
    specific capability methods (e.g. microsoft.send_email).
    """

    @abstractmethod
    def get_manifest(self) -> PluginManifest:
        """Return the plugin manifest."""

    @abstractmethod
    def handle(self, command: str, args: Dict[str, Any]) -> Any:
        """
        Handle a plugin command.

        Args:
            command: dot-notation command, e.g. "outlook.send"
            args:    command arguments from the execution plan
        Returns:
            Any serializable result
        """

    def is_available(self) -> bool:
        """Override to check runtime availability (e.g. token present)."""
        return True

    def on_enable(self) -> None:
        """Called when the plugin is enabled."""

    def on_disable(self) -> None:
        """Called when the plugin is disabled."""
