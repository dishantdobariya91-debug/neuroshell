"""Process capability with safe kill (critical process protection)."""
from __future__ import annotations
from typing import Any, Dict, Set
from neuroshell.adapters.factory import get_platform_adapter
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

PROTECTED_PIDS: Set[int] = {0, 1, 2, 3, 4}
PROTECTED_NAMES: Set[str] = {
    "systemd", "init", "launchd", "kernel", "kthreadd",
    "svchost.exe", "lsass.exe", "csrss.exe", "winlogon.exe",
    "smss.exe", "wininit.exe", "services.exe", "System",
}


class ProcessCapability:
    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        adapter = get_platform_adapter()
        dispatch = {
            "list_processes": self._list,
            "kill_process":   self._kill,
            "start_process":  self._start,
        }
        fn = dispatch.get(method)
        if fn is None:
            raise ValueError(f"Unknown process method: {method}")
        return fn(adapter, args)

    def _list(self, adapter, args):
        procs = adapter.list_processes()
        name_filter = args.get("name", "").lower()
        if name_filter:
            procs = [p for p in procs if name_filter in p.name.lower()]
        procs = sorted(procs, key=lambda p: p.cpu_percent, reverse=True)
        return {"count": len(procs), "processes": [p.model_dump() for p in procs[:100]]}

    def _kill(self, adapter, args):
        pid   = int(args["pid"])
        force = bool(args.get("force", False))
        if pid in PROTECTED_PIDS:
            raise PermissionError(f"PID {pid} is a protected system process and cannot be killed.")
        procs = adapter.list_processes()
        for p in procs:
            if p.pid == pid and p.name in PROTECTED_NAMES:
                raise PermissionError(
                    f"Process '{p.name}' (PID {pid}) is a critical system process. "
                    f"Use force=True only if you are certain."
                )
        success = adapter.kill_process(pid, force=force)
        logger.info("process_killed", pid=pid, force=force, success=success)
        return {"pid": pid, "killed": success}

    def _start(self, adapter, args):
        return adapter.start_process(args["command"], detach=bool(args.get("detach", False)))
