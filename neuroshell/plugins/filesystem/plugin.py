"""Filesystem plugin."""

from __future__ import annotations

from typing import Any, Dict

from neuroshell.plugins.base import BasePlugin, PluginManifest


class Plugin(BasePlugin):
    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="filesystem",
            version="0.1.0",
            description="Cross-platform file system operations",
            commands=["list", "read", "write", "delete", "move", "copy"],
            permissions=["filesystem:read", "filesystem:write"],
        )

    def handle(self, command: str, args: Dict[str, Any]) -> Any:
        from neuroshell.capabilities.filesystem import FilesystemCapability
        method_map = {
            "list":   "list_directory",
            "read":   "read_file",
            "write":  "write_file",
            "delete": "delete_file",
            "move":   "move_file",
            "copy":   "copy_file",
        }
        method = method_map.get(command, command)
        return FilesystemCapability().handle(method, args)
