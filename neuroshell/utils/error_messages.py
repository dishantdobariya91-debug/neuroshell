"""
User-friendly error messages with actionable guidance and "Did you mean?" suggestions.
"""
from __future__ import annotations
from typing import Optional

# Maps error pattern → (emoji + friendly message, what to do next)
ERROR_GUIDE = {
    "Microsoft authentication required": (
        "🔒 Microsoft account not connected",
        "neuro auth microsoft"
    ),
    "Invalid credentials": (
        "❌ Wrong email or password",
        "neuro auth login  — or use  neuro auth microsoft"
    ),
    "Token expired": (
        "⏰ Session expired",
        "neuro auth login"
    ),
    "Token has been revoked": (
        "🚫 Session revoked (logged out elsewhere)",
        "neuro auth login"
    ),
    "UGL STOP": (
        "🛑 Governance safety gate blocked this action",
        "neuro governance score  — or  neuro run \"...\" --dry-run"
    ),
    "ILP HOLD": (
        "⏸  System detected instability — action held",
        "neuro governance simulate  — or retry in a moment"
    ),
    "PRO safety hold": (
        "⚠️  Safety hold on high-risk override",
        "neuro run \"...\" --dry-run  — or  neuro run \"...\" --verbose"
    ),
    "protected system process": (
        "🛡️  That process is protected by the OS",
        "Use  neuro run \"kill process <pid> force=true\"  if you're certain"
    ),
    "Missing permissions": (
        "🔐 Missing PBAC permissions for this action",
        "neuro governance status"
    ),
    "Permission denied": (
        "🚫 OS or PBAC permission denied",
        "neuro governance status  — or run with elevated privileges"
    ),
    "quota exceeded": (
        "📊 Monthly execution quota reached",
        "neuro billing usage  — or visit  https://app.neuroshell.io/billing"
    ),
    "Rate limit exceeded": (
        "⏱️  Too many requests",
        "Wait a few seconds and try again"
    ),
    "is disabled": (
        "🔌 That plugin is disabled",
        "neuro plugin enable <plugin-name>"
    ),
    "is not available": (
        "🔌 Plugin not configured",
        "neuro plugin info <plugin-name>"
    ),
    "Plugin not found": (
        "❓ Plugin not found",
        "neuro plugin list"
    ),
    "Connection refused": (
        "📡 Cannot reach NeuroShell API",
        "neuro config mode local  — or  neuro doctor"
    ),
    "No such file or directory": (
        "📁 Path not found",
        "Check the path exists and try again"
    ),
    "timeout": (
        "⏰ Request timed out",
        "neuro config mode local  for offline mode"
    ),
    "Database unavailable": (
        "🗄️  Database not reachable",
        "make docker-up  — or check DATABASE_URL in .env"
    ),
    "ANTHROPIC_API_KEY": (
        "🤖 No AI API key set — using rule-based parser",
        "Add ANTHROPIC_API_KEY to .env for natural language AI mode"
    ),
}


def friendly_error(raw_error: str, action: Optional[str] = None) -> str:
    """Return a user-friendly error with emoji + guidance."""
    if not raw_error:
        return "❓ Unknown error — run  neuro doctor"

    raw_lower = raw_error.lower()
    for pattern, (msg, guidance) in ERROR_GUIDE.items():
        if pattern.lower() in raw_lower:
            return f"{msg}\n  [dim]→ Run: {guidance}[/dim]"

    prefix = f"Failed to execute '{action}'" if action else "Command failed"
    snippet = raw_error[:160].rstrip()
    return f"❌ {prefix}\n  {snippet}"


def format_suggestion(action: Optional[str], error: str) -> Optional[str]:
    """Return a context-specific 'Try this instead' tip."""
    if not action:
        return None
    tips = {
        "list_directory": "neuro run \"show files\"",
        "kill_process":   "neuro run \"list processes\"  to find the right PID first",
        "send_email":     "neuro auth microsoft  to connect your account first",
        "schedule_task":  "neuro run \"remind me tomorrow at 9am to ...\"",
        "run_shell_command": "neuro run \"<command>\" --dry-run  to preview first",
    }
    return tips.get(action)
