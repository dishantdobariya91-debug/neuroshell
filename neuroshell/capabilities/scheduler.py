"""Scheduler capability — unified response format across all OSes."""
from __future__ import annotations
from typing import Any, Dict
from neuroshell.adapters.factory import get_platform_adapter
from neuroshell.core.models import ScheduledTask


class SchedulerCapability:
    """OS-agnostic task scheduling with unified response format (checklist fix)."""

    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        adapter = get_platform_adapter()
        dispatch = {
            "schedule":    self._schedule,
            "list_tasks":  self._list,
            "cancel":      self._cancel,
        }
        fn = dispatch.get(method)
        if fn is None:
            raise ValueError(f"Unknown scheduler method: {method}")
        return fn(adapter, args)

    def _schedule(self, adapter, args):
        task = ScheduledTask(
            name=args.get("name", "neuroshell_task"),
            command=args["command"],
            when_iso=args.get("when", args.get("when_iso", "")),
        )
        raw = adapter.schedule_task(task)
        # Unified response format (checklist fix)
        return {
            "success":    raw.get("success", True),
            "task_id":    task.id,
            "task_name":  task.name,
            "when":       task.when_iso,
            "platform":   adapter.get_platform_name(),
            "platform_detail": raw,
        }

    def _list(self, adapter, args):
        tasks = adapter.list_scheduled_tasks()
        # Normalise platform-specific fields to unified format
        normalised = []
        for t in tasks:
            normalised.append({
                "name":     t.get("name") or t.get("task_name") or t.get("label") or "unknown",
                "status":   t.get("status") or "active",
                "next_run": t.get("next_run") or t.get("when_iso") or "",
                "raw":      t,
            })
        return {"count": len(normalised), "tasks": normalised,
                "platform": adapter.get_platform_name()}

    def _cancel(self, adapter, args):
        task_id = args["task_id"]
        success = adapter.cancel_scheduled_task(task_id)
        return {"task_id": task_id, "cancelled": success,
                "platform": adapter.get_platform_name()}
