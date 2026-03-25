"""
Deterministic execution templates for common high-frequency actions.

Instead of re-parsing known actions through AI every time, use stable
pre-defined templates. Hybrid approach: AI for intent, deterministic for execution.
"""
from __future__ import annotations
from typing import Any, Dict, Optional
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.models import ParsedIntent

# Stable templates for common actions — bypass AI re-interpretation
TEMPLATES: Dict[str, Dict[str, Any]] = {
    # Email
    "send email":           {"action": "send_email",   "category": ActionCategory.MICROSOFT, "risk": RiskLevel.MEDIUM},
    "send outlook email":   {"action": "send_email",   "category": ActionCategory.MICROSOFT, "risk": RiskLevel.MEDIUM},
    "send gmail":           {"action": "send_email",   "category": ActionCategory.MICROSOFT, "risk": RiskLevel.MEDIUM},

    # Files
    "show files":           {"action": "list_directory", "category": ActionCategory.FILESYSTEM, "risk": RiskLevel.LOW},
    "list files":           {"action": "list_directory", "category": ActionCategory.FILESYSTEM, "risk": RiskLevel.LOW},
    "find files":           {"action": "find_files",     "category": ActionCategory.SEARCH,     "risk": RiskLevel.LOW},

    # Processes
    "list processes":       {"action": "list_processes", "category": ActionCategory.PROCESS, "risk": RiskLevel.LOW},
    "running processes":    {"action": "list_processes", "category": ActionCategory.PROCESS, "risk": RiskLevel.LOW},
    "show processes":       {"action": "list_processes", "category": ActionCategory.PROCESS, "risk": RiskLevel.LOW},

    # Web
    "search web":           {"action": "web_search",  "category": ActionCategory.WEB,        "risk": RiskLevel.LOW},
    "google":               {"action": "web_search",  "category": ActionCategory.WEB,        "risk": RiskLevel.LOW},
    "open browser":         {"action": "open_browser","category": ActionCategory.WEB,        "risk": RiskLevel.LOW},

    # Python
    "run python":           {"action": "run_python",  "category": ActionCategory.PYTHON,     "risk": RiskLevel.MEDIUM},
    "pip install":          {"action": "pip_install", "category": ActionCategory.PYTHON,     "risk": RiskLevel.MEDIUM},

    # Calendar
    "list calendar":        {"action": "list_calendar_events", "category": ActionCategory.MICROSOFT, "risk": RiskLevel.LOW},
    "calendar events":      {"action": "list_calendar_events", "category": ActionCategory.MICROSOFT, "risk": RiskLevel.LOW},

    # Scheduler
    "remind me":            {"action": "schedule_task","category": ActionCategory.SCHEDULER,  "risk": RiskLevel.MEDIUM},
    "set reminder":         {"action": "schedule_task","category": ActionCategory.SCHEDULER,  "risk": RiskLevel.MEDIUM},
}


def match_template(raw_input: str) -> Optional[ParsedIntent]:
    """
    Try to match raw_input against known templates for deterministic execution.
    Returns a ParsedIntent if matched, None if should go through AI parser.
    """
    lower = raw_input.lower().strip()

    for phrase, tmpl in TEMPLATES.items():
        if lower.startswith(phrase) or phrase in lower[:40]:
            return ParsedIntent(
                raw_input               = raw_input,
                action                  = tmpl["action"],
                category                = tmpl["category"],
                parameters              = _extract_params(raw_input, tmpl["action"]),
                confidence              = 1.0,     # deterministic = 100%
                natural_language_summary = f"{tmpl['action']} (template match)",
            )
    return None


def _extract_params(raw: str, action: str) -> Dict[str, Any]:
    """Extract key parameters from raw input for known actions."""
    params: Dict[str, Any] = {}
    lower  = raw.lower()

    if action == "send_email":
        # "send email to X subject Y body Z"
        if " to " in lower:
            after_to = raw.split(" to ", 1)[1]
            parts = after_to.split(" subject ", 1)
            params["to"] = parts[0].strip()
            if len(parts) > 1:
                body_parts = parts[1].split(" body ", 1)
                params["subject"] = body_parts[0].strip()
                if len(body_parts) > 1:
                    params["body"] = body_parts[1].strip()

    elif action in ("list_directory", "find_files"):
        if " in " in lower:
            params["path"] = raw.split(" in ", 1)[1].strip()

    elif action == "web_search":
        for kw in ("search web for ", "google ", "search for ", "search online for "):
            if lower.startswith(kw):
                params["query"] = raw[len(kw):].strip()
                break

    elif action == "run_python":
        for kw in ("run python code ", "run python ", "execute python "):
            if lower.startswith(kw):
                params["code"] = raw[len(kw):].strip()
                break

    elif action == "pip_install":
        parts = lower.split("pip install", 1)
        if len(parts) > 1:
            params["package"] = parts[1].strip()

    return params
