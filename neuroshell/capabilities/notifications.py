"""Notification capability."""

from __future__ import annotations

from typing import Any, Dict

from neuroshell.adapters.factory import get_platform_adapter


class NotificationCapability:
    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        if method == "send":
            adapter = get_platform_adapter()
            title   = args.get("title", "NeuroShell")
            message = args.get("message", args.get("body", ""))
            urgency = args.get("urgency", "normal")
            success = adapter.send_notification(title, message, urgency)
            return {"sent": success, "title": title, "message": message}
        raise ValueError(f"Unknown notification method: {method}")
