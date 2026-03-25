"""Shell capability — run arbitrary shell commands through the active adapter."""

from __future__ import annotations

from typing import Any, Dict

from neuroshell.adapters.factory import get_platform_adapter


class ShellCapability:
    def handle(self, method: str, args: Dict[str, Any]) -> Any:
        adapter = get_platform_adapter()
        if method == "run_command":
            return self._run(adapter, args)
        raise ValueError(f"Unknown shell method: {method}")

    def _run(self, adapter, args):
        command  = args.get("command") or args.get("raw_command", "")
        cwd      = args.get("cwd")
        timeout  = int(args.get("timeout", 30))
        result   = adapter.run_shell_command(command, cwd=cwd, timeout=timeout)
        return result.model_dump()
