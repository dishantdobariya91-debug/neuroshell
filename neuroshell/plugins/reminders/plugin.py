"""Reminders plugin."""

from __future__ import annotations

import asyncio
from typing import Any, Dict

from neuroshell.plugins.base import BasePlugin, PluginManifest


class Plugin(BasePlugin):
    def get_manifest(self) -> PluginManifest:
        return PluginManifest(
            name="reminders",
            version="0.1.0",
            description="Natural language reminder scheduling",
            commands=["create", "list"],
            permissions=["scheduler:write", "notify:send"],
        )

    def handle(self, command: str, args: Dict[str, Any]) -> Any:
        from neuroshell.services.reminder_service import ReminderService
        svc = ReminderService()
        if command == "create":
            return asyncio.run(svc.create_reminder(
                message=args.get("message", ""),
                when_expression=args.get("when", ""),
            ))
        if command == "list":
            return asyncio.run(svc.list_reminders())
        raise ValueError(f"Unknown reminders command: {command}")
