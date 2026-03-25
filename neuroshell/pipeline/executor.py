"""
Executor — runs an ExecutionPlan via the SDKAdapter governance boundary.

Gap fix: now registers 'microsoft' capability handler so that
natural-language Microsoft commands execute end-to-end.
"""
from __future__ import annotations
import time
from typing import Any, Callable, Dict, Optional
from neuroshell.core.enums import ExecutionStatus, Platform
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, ExecutionResult

logger = get_logger(__name__)


class Executor:
    def __init__(self):
        self._capability_handlers: Dict[str, Callable] = {}
        self._register_default_capabilities()
        self._sdk_adapter: Optional[Any] = None

    def execute(self, plan: ExecutionPlan) -> ExecutionResult:
        logger.info("executing_plan", plan_id=plan.id, capability=plan.capability,
                    method=plan.method, exec_class=plan.execution_class)
        handler = self._capability_handlers.get(plan.capability)
        if handler is None:
            return self._error_result(plan, f"No handler registered for capability: {plan.capability}")
        sdk = self._get_sdk_adapter()
        return sdk.execute(plan, handler)

    def register_capability(self, name: str, handler: Callable) -> None:
        self._capability_handlers[name] = handler
        logger.debug("capability_registered", name=name)

    def get_chain_status(self) -> Dict[str, Any]:
        return self._get_sdk_adapter().get_chain_status()

    def _get_sdk_adapter(self):
        if self._sdk_adapter is None:
            from neuroshell.sdk.adapter import SDKAdapter
            self._sdk_adapter = SDKAdapter()
        return self._sdk_adapter

    def _register_default_capabilities(self) -> None:
        from neuroshell.capabilities.filesystem import FilesystemCapability
        from neuroshell.capabilities.process import ProcessCapability
        from neuroshell.capabilities.shell import ShellCapability
        from neuroshell.capabilities.scheduler import SchedulerCapability
        from neuroshell.capabilities.notifications import NotificationCapability
        from neuroshell.capabilities.microsoft import MicrosoftCapability
        from neuroshell.capabilities.search import SearchCapability
        from neuroshell.capabilities.web import WebCapability
        from neuroshell.capabilities.launcher import LauncherCapability
        from neuroshell.capabilities.terminal import TerminalCapability
        self.register_capability("filesystem",   FilesystemCapability().handle)
        self.register_capability("process",      ProcessCapability().handle)
        self.register_capability("shell",        ShellCapability().handle)
        self.register_capability("scheduler",    SchedulerCapability().handle)
        self.register_capability("notification", NotificationCapability().handle)
        self.register_capability("microsoft",    MicrosoftCapability().handle)
        self.register_capability("search",       SearchCapability().handle)
        self.register_capability("web",          WebCapability().handle)
        self.register_capability("launcher",     LauncherCapability().handle)
        self.register_capability("terminal",     TerminalCapability().handle)
        self.register_capability("python",       TerminalCapability().handle)

    def _error_result(self, plan: ExecutionPlan, error: str,
                      status: ExecutionStatus = ExecutionStatus.FAILED) -> ExecutionResult:
        logger.error("execution_failed", plan_id=plan.id, error=error)
        return ExecutionResult(plan_id=plan.id, status=status, error=error,
                               platform=self._get_platform())

    @staticmethod
    def _get_platform() -> Platform:
        from neuroshell.adapters.factory import get_platform_name
        try:
            return Platform(get_platform_name())
        except Exception:
            return Platform.UNKNOWN
