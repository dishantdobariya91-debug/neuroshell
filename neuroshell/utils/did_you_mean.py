"""
"Did you mean…?" suggestions for CLI commands.

Uses difflib sequence matching to find close matches in:
  - Known neuro CLI commands
  - Known action names
  - Plugin names
"""
from __future__ import annotations
import difflib
from typing import Optional

CLI_COMMANDS = [
    "run", "doctor", "history", "auth login", "auth logout",
    "auth status", "auth microsoft",
    "plugin list", "plugin enable", "plugin disable", "plugin info",
    "config show", "config mode",
    "governance status", "governance simulate", "governance score",
    "governance chain",
]

KNOWN_ACTIONS = [
    # File search
    "find files named", "search for files", "find files containing",
    "find large files", "find recent files", "find by extension",
    # Web
    "search web for", "google", "search online for", "open browser",
    "open website", "search the web",
    # App launcher
    "open chrome", "open notepad", "open calculator", "open vscode",
    "open terminal", "open explorer", "open spotify", "launch app",
    "open firefox", "open discord", "open slack",
    # Python / terminal
    "run python code", "run python script", "execute python",
    "run bash command", "run powershell command", "pip install",
    "run linux command", "run terminal command",
    "list files", "show files", "list directory",
    "list processes", "show processes", "running processes",
    "kill process", "kill pid",
    "run command", "execute command", "run shell",
    "schedule reminder", "remind me", "create reminder",
    "send email", "send outlook email",
    "create calendar event", "list events",
    "send teams message",
    "send notification", "show notification",
    "read file", "write file", "delete file", "copy file", "move file",
]


def suggest_command(raw_input: str, n: int = 1, cutoff: float = 0.55) -> Optional[str]:
    """
    Return the closest matching known action phrase, or None.

    Example:
        "lits files" → "list files"
        "kill proess 123" → "kill process"
    """
    lower = raw_input.lower().strip()
    matches = difflib.get_close_matches(lower, KNOWN_ACTIONS, n=n, cutoff=min(cutoff, 0.40))
    if matches:
        return matches[0]
    # Try word-by-word partial match
    for action in KNOWN_ACTIONS:
        words_input  = set(lower.split())
        words_action = set(action.split())
        if words_input & words_action:  # any word overlap triggers suggestion
            return action
    return None


def suggest_cli_command(partial: str, n: int = 3, cutoff: float = 0.5) -> list[str]:
    """Return closest CLI sub-commands for a partial/misspelled command."""
    lower = partial.lower().strip()
    return difflib.get_close_matches(lower, CLI_COMMANDS, n=n, cutoff=cutoff)
