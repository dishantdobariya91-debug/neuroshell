"""
Planner — converts ParsedIntent into a concrete ExecutionPlan.

Gap fixes:
  - Complete Microsoft intent mapping (send_email, create_event, teams)
  - Scheduler unified response handling
  - Better fallback for unmapped actions
  - Confidence → risk escalation logic
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.errors import PlanningError
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan, ParsedIntent
from neuroshell.control.ilp_engine import ILPEngine

logger = get_logger(__name__)

# Maps action → (capability, method, risk_level)
ACTION_MAP: Dict[str, Tuple[str, str, RiskLevel]] = {
    # ── Filesystem ────────────────────────────────────────────────────────
    "list_directory":       ("filesystem", "list_directory",   RiskLevel.LOW),
    "read_file":            ("filesystem", "read_file",        RiskLevel.LOW),
    "write_file":           ("filesystem", "write_file",       RiskLevel.MEDIUM),
    "delete_file":          ("filesystem", "delete_file",      RiskLevel.HIGH),
    "move_file":            ("filesystem", "move_file",        RiskLevel.MEDIUM),
    "copy_file":            ("filesystem", "copy_file",        RiskLevel.MEDIUM),
    "create_directory":     ("filesystem", "write_file",       RiskLevel.MEDIUM),
    # ── Process ───────────────────────────────────────────────────────────
    "list_processes":       ("process",    "list_processes",   RiskLevel.LOW),
    "kill_process":         ("process",    "kill_process",     RiskLevel.HIGH),
    "start_process":        ("process",    "start_process",    RiskLevel.MEDIUM),
    # ── Shell ─────────────────────────────────────────────────────────────
    "run_shell_command":    ("shell",      "run_command",      RiskLevel.MEDIUM),
    "run_command":          ("shell",      "run_command",      RiskLevel.MEDIUM),
    # ── Scheduler ─────────────────────────────────────────────────────────
    "schedule_task":        ("scheduler",  "schedule",         RiskLevel.MEDIUM),
    "create_reminder":      ("scheduler",  "schedule",         RiskLevel.MEDIUM),
    "list_scheduled_tasks": ("scheduler",  "list_tasks",       RiskLevel.LOW),
    "list_reminders":       ("scheduler",  "list_tasks",       RiskLevel.LOW),
    "cancel_task":          ("scheduler",  "cancel",           RiskLevel.MEDIUM),
    "cancel_reminder":      ("scheduler",  "cancel",           RiskLevel.MEDIUM),
    # ── Notification ──────────────────────────────────────────────────────
    "send_notification":    ("notification","send",            RiskLevel.LOW),
    # ── Microsoft (full mapping — gap fix) ────────────────────────────────
    "send_email":           ("microsoft",  "send_email",       RiskLevel.MEDIUM),
    "send_outlook_email":   ("microsoft",  "send_email",       RiskLevel.MEDIUM),
    "send_outlook":         ("microsoft",  "send_email",       RiskLevel.MEDIUM),
    "email":                ("microsoft",  "send_email",       RiskLevel.MEDIUM),
    "create_calendar_event":("microsoft",  "create_event",     RiskLevel.MEDIUM),
    "add_calendar_event":   ("microsoft",  "create_event",     RiskLevel.MEDIUM),
    "create_meeting":       ("microsoft",  "create_event",     RiskLevel.MEDIUM),
    "schedule_meeting":     ("microsoft",  "create_event",     RiskLevel.MEDIUM),
    "list_calendar_events": ("microsoft",  "list_events",      RiskLevel.LOW),
    "list_events":          ("microsoft",  "list_events",      RiskLevel.LOW),
    "send_teams_message":   ("microsoft",  "send_teams",       RiskLevel.MEDIUM),
    "teams_message":        ("microsoft",  "send_teams",       RiskLevel.MEDIUM),
    "send_teams":           ("microsoft",  "send_teams",       RiskLevel.MEDIUM),
    # ── File Search ───────────────────────────────────────────────────────────
    "find_files":           ("search",   "find_files",        RiskLevel.LOW),
    "find_by_content":      ("search",   "find_by_content",   RiskLevel.LOW),
    "find_by_extension":    ("search",   "find_by_extension", RiskLevel.LOW),
    "find_recent":          ("search",   "find_recent",       RiskLevel.LOW),
    "find_large":           ("search",   "find_large",        RiskLevel.LOW),
    "search":               ("search",   "find_files",        RiskLevel.LOW),
    "search_files":         ("search",   "find_files",        RiskLevel.LOW),
    # ── Web ───────────────────────────────────────────────────────────────────
    "web_search":           ("web",      "web_search",        RiskLevel.LOW),
    "open_browser":         ("web",      "open_browser",      RiskLevel.LOW),
    "open_url":             ("web",      "open_browser",      RiskLevel.LOW),
    "fetch_page":           ("web",      "fetch_page",        RiskLevel.LOW),
    "google":               ("web",      "web_search",        RiskLevel.LOW),
    "duckduckgo":           ("web",      "web_search",        RiskLevel.LOW),
    # ── App Launcher ──────────────────────────────────────────────────────────
    "launch_app":           ("launcher", "launch_app",        RiskLevel.LOW),
    "open_app":             ("launcher", "open_app",          RiskLevel.LOW),
    "list_apps":            ("launcher", "list_apps",         RiskLevel.LOW),
    "start_app":            ("launcher", "launch_app",        RiskLevel.LOW),
    # ── Salesforce ────────────────────────────────────────────────────────────
    "create_salesforce_contact": ("salesforce", "sf_create_contact", RiskLevel.MEDIUM),
    "sf_create_contact":        ("salesforce", "sf_create_contact", RiskLevel.MEDIUM),
    "sf_create_lead":           ("salesforce", "sf_create_lead",    RiskLevel.MEDIUM),
    "sf_query":                 ("salesforce", "sf_query",          RiskLevel.LOW),
    "sf_create_task":           ("salesforce", "sf_create_task",    RiskLevel.MEDIUM),
    # ── Clio ──────────────────────────────────────────────────────────────────
    "create_note":              ("clio",       "clio_create_note",  RiskLevel.LOW),
    "clio_create_note":         ("clio",       "clio_create_note",  RiskLevel.LOW),
    "create_note":              ("notification","send",              RiskLevel.LOW),
    "create_clio_note":         ("clio",       "clio_create_note",  RiskLevel.LOW),
    "clio_create_task":         ("clio",       "clio_create_task",  RiskLevel.MEDIUM),
    "clio_list_matters":        ("clio",       "clio_list_matters", RiskLevel.LOW),
    # ── Clio actions ──────────────────────────────────────────────────────────────
    "clio_create_note":     ("microsoft", "create_note",      RiskLevel.MEDIUM),
    "clio_create_task":     ("microsoft", "clio_create_task", RiskLevel.MEDIUM),
    "clio_list_matters":    ("microsoft", "clio_list_matters",RiskLevel.LOW),
    "create_note":          ("microsoft", "create_note",      RiskLevel.MEDIUM),
    "create_clio_note":     ("microsoft", "create_note",      RiskLevel.MEDIUM),
    # ── Salesforce actions ────────────────────────────────────────────────────────
    "create_salesforce_contact": ("microsoft", "generic",     RiskLevel.MEDIUM),
    "salesforce_create_contact": ("microsoft", "generic",     RiskLevel.MEDIUM),
    "sf_create_contact":         ("microsoft", "generic",     RiskLevel.MEDIUM),
    # ── Browser automation ────────────────────────────────────────────────────
    "fill_web_form":        ("browser",  "fill_web_form",     RiskLevel.HIGH),
    "click_website_button": ("browser",  "click_element",     RiskLevel.HIGH),
    "browser_login":        ("browser",  "browser_login",     RiskLevel.HIGH),
    "browser_form_submit":  ("browser",  "fill_web_form",     RiskLevel.HIGH),
    "portal_automation":    ("browser",  "portal_automation", RiskLevel.HIGH),
    "fill_uscis_form":      ("browser",  "fill_web_form",     RiskLevel.HIGH),
    "web_automation":       ("browser",  "web_automation",    RiskLevel.HIGH),
    # ── SSH / Server automation ───────────────────────────────────────────────
    "ssh_run_command":      ("ssh",      "ssh_run",           RiskLevel.HIGH),
    "restart_remote_service":("ssh",     "restart_service",   RiskLevel.HIGH),
    "stop_remote_service":  ("ssh",      "stop_service",      RiskLevel.HIGH),
    "start_remote_service": ("ssh",      "start_service",     RiskLevel.HIGH),
    "ssh_run_script":       ("ssh",      "run_script",        RiskLevel.HIGH),
    "remote_shell":         ("ssh",      "remote_shell",      RiskLevel.HIGH),
    "deploy_to_server":     ("ssh",      "deploy",            RiskLevel.HIGH),
    "check_server_status":  ("ssh",      "check_status",      RiskLevel.LOW),
    "collect_server_logs":  ("ssh",      "collect_logs",      RiskLevel.LOW),
    # ── Python / Terminal ─────────────────────────────────────────────────────
    "run_python":           ("terminal", "run_python",        RiskLevel.MEDIUM),
    "python_code":          ("terminal", "run_python",        RiskLevel.MEDIUM),
    "execute_python":       ("terminal", "run_python",        RiskLevel.MEDIUM),
    "pip_install":          ("terminal", "pip_install",       RiskLevel.MEDIUM),
    "install_package":      ("terminal", "pip_install",       RiskLevel.MEDIUM),
    "bash":                 ("terminal", "bash",              RiskLevel.MEDIUM),
    "powershell":           ("terminal", "powershell",        RiskLevel.MEDIUM),
    "zsh":                  ("terminal", "zsh",               RiskLevel.MEDIUM),
    "run_shell":            ("terminal", "run_shell",         RiskLevel.MEDIUM),
    "run_script":           ("terminal", "run_script",        RiskLevel.MEDIUM),
    "execute_command":      ("terminal", "run_shell",         RiskLevel.MEDIUM),
    "terminal":             ("terminal", "run_shell",         RiskLevel.MEDIUM),
}

# Category → best-guess fallback mapping
CATEGORY_FALLBACK: Dict[ActionCategory, Tuple[str, str, RiskLevel]] = {
    ActionCategory.FILESYSTEM:   ("filesystem", "list_directory", RiskLevel.LOW),
    ActionCategory.PROCESS:      ("process",    "list_processes", RiskLevel.LOW),
    ActionCategory.SHELL:        ("shell",       "run_command",   RiskLevel.MEDIUM),
    ActionCategory.SCHEDULER:    ("scheduler",   "list_tasks",    RiskLevel.LOW),
    ActionCategory.MICROSOFT:    ("microsoft",   "generic",       RiskLevel.MEDIUM),
    ActionCategory.NOTIFICATION: ("notification","send",          RiskLevel.LOW),
    ActionCategory.SEARCH:       ("search",      "find_files",    RiskLevel.LOW),
    ActionCategory.WEB:          ("web",          "web_search",   RiskLevel.LOW),
    ActionCategory.LAUNCHER:     ("launcher",     "launch_app",   RiskLevel.LOW),
    ActionCategory.PYTHON:       ("terminal",     "run_python",   RiskLevel.MEDIUM),
    # Extended categories for browser/SSH
    ActionCategory.UNKNOWN:      ("notification",  "send",         RiskLevel.LOW),  # safe fallback
    ActionCategory.NETWORK:      ("shell",       "run_command",   RiskLevel.MEDIUM),
    ActionCategory.SYSTEM:       ("shell",       "run_command",   RiskLevel.MEDIUM),
}


class Planner:
    """Turn a ParsedIntent into a runnable ExecutionPlan."""

    def __init__(self):
        self._ilp = ILPEngine()

    def plan(self, intent: ParsedIntent) -> ExecutionPlan:
        logger.info("planning", action=intent.action, category=intent.category)

        mapping = ACTION_MAP.get(intent.action)
        if mapping is None:
            mapping = CATEGORY_FALLBACK.get(
                intent.category,
                ("shell", "run_command", RiskLevel.MEDIUM),
            )
            logger.debug("planner_fallback_used", action=intent.action,
                         category=intent.category, mapped_to=mapping[1])

        capability, method, risk = mapping

        # Escalate risk when AI confidence is low
        if intent.confidence < 0.5 and risk == RiskLevel.LOW:
            risk = RiskLevel.MEDIUM
            logger.debug("risk_escalated_low_confidence", confidence=intent.confidence)

        # Always require confirmation for high/critical
        if risk in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            intent.requires_confirmation = True

        plan = ExecutionPlan(
            intent=intent,
            capability=capability,
            method=method,
            args=self._normalize_args(intent, method),
            risk_level=risk,
        )

        return self._ilp.classify(plan)

    def _normalize_args(self, intent: ParsedIntent, method: str) -> Dict[str, Any]:
        params = dict(intent.parameters)

        # Normalize common aliases
        alias_map = {
            "directory": "path", "folder": "path", "file": "path",
            "cmd":       "command", "shell_command": "command",
            "recipient": "to", "receiver": "to",
            "title":     "subject",
            "text":      "body", "content": "body",
            "task_name": "task_id", "job_name": "task_id",
        }
        for alias, canonical in alias_map.items():
            if alias in params and canonical not in params:
                params[canonical] = params.pop(alias)

        # For shell commands: if raw_command is present but command isn't, use it
        if "raw_command" in params and "command" not in params:
            params["command"] = params.pop("raw_command")

        # For launcher: extract app name from raw_input if not already in params
        if method in ("launch_app", "open_app", "start_app") and not params.get("app"):
            raw = intent.raw_input.lower()
            # Strip action words to get app name
            for prefix in ["open app", "launch app", "start app", "open the",
                           "launch the", "start the", "open", "launch", "start"]:
                if raw.startswith(prefix):
                    app_candidate = raw[len(prefix):].strip().split()[0] if raw[len(prefix):].strip() else ""
                    if app_candidate:
                        params["app"] = app_candidate
                    break

        # For web search: extract query from raw_input if not in params
        if method in ("web_search", "google", "duckduckgo") and not params.get("query"):
            raw = intent.raw_input
            for prefix in ["search web for", "search the web for", "google",
                           "search online for", "search for", "search about",
                           "web search", "look up", "duckduckgo"]:
                if raw.lower().startswith(prefix):
                    params["query"] = raw[len(prefix):].strip()
                    break
            if not params.get("query"):
                params["query"] = raw

        # For browser: extract URL from raw_input
        if method in ("open_browser", "open_url") and not params.get("url"):
            raw = intent.raw_input
            for prefix in ["open browser", "open url", "go to", "visit",
                           "navigate to", "browse to", "open website"]:
                if raw.lower().startswith(prefix):
                    params["url"] = raw[len(prefix):].strip()
                    break
            if not params.get("url"):
                params["url"] = raw

        # For python: extract code from raw_input
        if method == "run_python" and not params.get("code"):
            raw = intent.raw_input
            for prefix in ["run python code", "execute python", "python code",
                           "run python", "python"]:
                if raw.lower().startswith(prefix):
                    params["code"] = raw[len(prefix):].strip()
                    break

        # For terminal/shell: extract command from raw_input
        if method in ("bash", "powershell", "zsh", "run_shell") and not params.get("command"):
            raw = intent.raw_input
            for prefix in ["run bash command", "run bash", "bash command",
                           "run powershell command", "run powershell",
                           "powershell command", "run linux command",
                           "linux command", "run macos command", "zsh command",
                           "run shell command", "terminal command"]:
                if raw.lower().startswith(prefix):
                    params["command"] = raw[len(prefix):].strip()
                    break

        # For pip install: extract package name
        if method == "pip_install" and not params.get("package"):
            raw = intent.raw_input
            for prefix in ["pip install", "install package", "install library",
                           "install module"]:
                if raw.lower().startswith(prefix):
                    params["package"] = raw[len(prefix):].strip()
                    break

        # For file search: extract query
        if method in ("find_files", "search_files") and not params.get("query"):
            raw = intent.raw_input
            for prefix in ["find files named", "find files called", "search for files named",
                           "find file named", "search for file", "find files",
                           "locate file", "find document"]:
                if raw.lower().startswith(prefix):
                    params["query"] = raw[len(prefix):].strip()
                    break
            if not params.get("query"):
                params["query"] = intent.raw_input

        return params
