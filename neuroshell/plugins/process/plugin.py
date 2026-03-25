"""Process management plugin."""

from __future__ import annotations

from typing import Any, Dict

from neuroshell.plugins.base import BasePlugin, PluginManifest


class Plugin(BasePlugin):
    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="process",
            version="0.1.0",
            description="Cross-platform process management",
            commands=["list", "kill", "start"],
            permissions=["process:read", "process:kill"],
        )

    def handle(self, command: str, args: Dict[str, Any]) -> Any:
        from neuroshell.capabilities.process import ProcessCapability
        method_map = {"list": "list_processes", "kill": "kill_process", "start": "start_process"}
        return ProcessCapability().handle(method_map.get(command, command), args)
