"""
Unified Direct Execution Engine.

Decides between browser, SSH, and local OS execution for Direct mode.
This is the single entry point for all Direct-mode actions.

Direct engine selection:
  BROWSER → actions involving web pages, forms, portals
  SSH     → actions on remote Linux/Windows servers
  LOCAL   → filesystem, process, shell, scheduler, notifications
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

from neuroshell.core.enums import ExecutionStatus
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, ExecutionResult

logger = get_logger(__name__)


class DirectEngine(str, Enum):
    BROWSER = "browser"
    SSH     = "ssh"
    LOCAL   = "local"


# Actions that require browser engine
BROWSER_ACTIONS = {
    "fill_web_form", "click_website_button", "browser_login",
    "browser_form_submit", "open_admin_portal", "fill_uscis_form",
    "web_automation", "portal_automation", "scrape_page",
}

# Actions that require SSH engine
SSH_ACTIONS = {
    "ssh_run_command", "restart_remote_service", "stop_remote_service",
    "start_remote_service", "ssh_run_script", "remote_shell",
    "deploy_to_server", "check_server_status", "collect_server_logs",
}

# All others → LOCAL
LOCAL_ACTIONS = {
    "list_directory", "read_file", "write_file", "delete_file",
    "list_processes", "kill_process", "run_shell_command",
    "schedule_task", "send_notification",
    "web_search", "open_browser", "find_files",
    "launch_app", "run_python", "bash", "powershell",
}


@dataclass
class DirectResult:
    success:    bool
    engine:     DirectEngine
    action:     str
    output:     Dict[str, Any] = field(default_factory=dict)
    error:      str = ""
    evidence:   Dict[str, Any] = field(default_factory=dict)


def select_engine(action: str, plan_capability: str = "") -> DirectEngine:
    """Select the best Direct engine for this action."""
    if action in BROWSER_ACTIONS:
        return DirectEngine.BROWSER
    if action in SSH_ACTIONS:
        return DirectEngine.SSH
    if plan_capability in ("browser", "web_automation"):
        return DirectEngine.BROWSER
    if plan_capability in ("ssh", "servers"):
        return DirectEngine.SSH
    return DirectEngine.LOCAL


class DirectExecutor:
    """
    Unified entry point for Direct-mode execution.
    Dispatches to browser, SSH, or local OS engine.
    """

    def execute(self, plan: ExecutionPlan) -> ExecutionResult:
        """Execute via the appropriate Direct engine."""
        engine = select_engine(plan.intent.action, plan.capability)
        logger.info("direct_execute", action=plan.intent.action,
                    engine=engine.value, capability=plan.capability)

        if engine == DirectEngine.BROWSER:
            return self._execute_browser(plan)
        elif engine == DirectEngine.SSH:
            return self._execute_ssh(plan)
        else:
            return self._execute_local(plan)

    def dry_run(self, plan: ExecutionPlan) -> ExecutionResult:
        """Preview what would happen without executing."""
        engine = select_engine(plan.intent.action, plan.capability)

        preview = {
            "dry_run":    True,
            "mode":       "direct",
            "engine":     engine.value,
            "action":     plan.intent.action,
            "capability": plan.capability,
            "method":     plan.method,
            "risk_level": plan.risk_level.value,
        }

        if engine == DirectEngine.BROWSER:
            preview["target"]    = plan.args.get("url", plan.args.get("domain", ""))
            preview["steps"]     = plan.args.get("steps", [])
            preview["message"]   = f"Would automate browser → {preview['target']}"
            preview["requires"]  = "playwright install chromium"
        elif engine == DirectEngine.SSH:
            preview["host"]      = plan.args.get("host", "")
            preview["command"]   = plan.args.get("command", "")
            preview["message"]   = f"Would SSH into {preview['host']} → run: {preview['command']}"
            preview["requires"]  = "paramiko"
        else:
            preview["message"]   = f"Would execute {plan.intent.action} via local OS ({plan.capability})"

        return ExecutionResult(
            plan_id=plan.id, status=ExecutionStatus.SUCCESS,
            output=preview,
            platform=self._get_platform(),
        )

    # ── Browser engine ─────────────────────────────────────────────────────
    def _execute_browser(self, plan: ExecutionPlan) -> ExecutionResult:
        try:
            from neuroshell.direct.browser.agent import fill_form, BrowserAgent, BrowserStep

            url   = plan.args.get("url", plan.args.get("domain", ""))
            steps = plan.args.get("steps", [])

            if plan.intent.action == "fill_web_form" and url:
                form_data = plan.args.get("form_data", {})
                submit    = plan.args.get("submit_selector")
                result    = asyncio.run(fill_form(url, form_data, submit))
                return ExecutionResult(
                    plan_id=plan.id,
                    status=ExecutionStatus.SUCCESS if result.success else ExecutionStatus.FAILED,
                    output={
                        "engine":     "browser",
                        "url":        url,
                        "form_filled": result.success,
                        "page_url":   result.page_url,
                        "screenshots": len(result.screenshots),
                    },
                    error=result.error,
                    metadata={"evidence": result.evidence},
                    platform=self._get_platform(),
                )

            # Generic browser steps
            browser_steps = [
                BrowserStep(action=s.get("action", "navigate"),
                            target=s.get("target", ""),
                            value=s.get("value", ""))
                for s in steps
            ]

            async def _run():
                async with BrowserAgent() as agent:
                    return await agent.run_steps(browser_steps)

            result = asyncio.run(_run())
            return ExecutionResult(
                plan_id=plan.id,
                status=ExecutionStatus.SUCCESS if result.success else ExecutionStatus.FAILED,
                output={"engine": "browser", "steps_run": len(browser_steps),
                        "page_url": result.page_url,
                        "page_text_preview": result.page_text[:200]},
                error=result.error,
                metadata={"evidence": result.evidence},
                platform=self._get_platform(),
            )

        except ImportError:
            return ExecutionResult(
                plan_id=plan.id, status=ExecutionStatus.FAILED,
                error="Browser automation unavailable. "
                      "Run: pip install 'neuroshell[direct]' && playwright install chromium",
                platform=self._get_platform(),
            )
        except Exception as e:
            return ExecutionResult(
                plan_id=plan.id, status=ExecutionStatus.FAILED,
                error=f"Browser execution failed: {e}",
                platform=self._get_platform(),
            )

    # ── SSH engine ─────────────────────────────────────────────────────────
    def _execute_ssh(self, plan: ExecutionPlan) -> ExecutionResult:
        try:
            from neuroshell.direct.servers.ssh_agent import SSHAgent

            host     = plan.args.get("host", "")
            command  = plan.args.get("command", "")
            username = plan.args.get("username", plan.args.get("user", ""))
            password = plan.args.get("password")
            key_path = plan.args.get("key_path")

            if not host or not command:
                return ExecutionResult(
                    plan_id=plan.id, status=ExecutionStatus.FAILED,
                    error="SSH requires 'host' and 'command' arguments",
                    platform=self._get_platform(),
                )

            agent  = SSHAgent(host, username, password=password, key_path=key_path)
            result = agent.run(command)

            return ExecutionResult(
                plan_id=plan.id,
                status=ExecutionStatus.SUCCESS if result.success else ExecutionStatus.FAILED,
                output={
                    "engine":     "ssh",
                    "host":       host,
                    "command":    command,
                    "stdout":     result.stdout,
                    "exit_code":  result.exit_code,
                    "duration_s": result.duration_s,
                },
                error=result.stderr if not result.success else "",
                metadata={"evidence": result.evidence},
                duration_seconds=result.duration_s,
                platform=self._get_platform(),
            )

        except ImportError:
            return ExecutionResult(
                plan_id=plan.id, status=ExecutionStatus.FAILED,
                error="SSH unavailable. Run: pip install 'neuroshell[direct]'",
                platform=self._get_platform(),
            )
        except Exception as e:
            return ExecutionResult(
                plan_id=plan.id, status=ExecutionStatus.FAILED,
                error=f"SSH execution failed: {e}",
                platform=self._get_platform(),
            )

    # ── Local OS engine ────────────────────────────────────────────────────
    def _execute_local(self, plan: ExecutionPlan) -> ExecutionResult:
        """Delegate to the existing Executor for all local OS actions."""
        from neuroshell.pipeline.executor import Executor
        return Executor().execute(plan)

    @staticmethod
    def _get_platform():
        from neuroshell.core.enums import Platform
        from neuroshell.adapters.factory import get_platform_name
        try:
            return Platform(get_platform_name())
        except Exception:
            return Platform.UNKNOWN
