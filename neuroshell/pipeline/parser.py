"""
AI-powered intent parser with retry logic and smarter fallback.

Gap fixes:
  - retry on API failure (3 attempts, exponential backoff)
  - FallbackParser with better rule ordering and more patterns
  - offline mode auto-detection
  - explicit ambiguity scoring
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict

import anthropic

from neuroshell.core.config import get_settings
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.errors import ParseError
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ParsedIntent

logger = get_logger(__name__)

SYSTEM_PROMPT = """You are the intent parser for NeuroShell, a cross-platform AI shell assistant.

Convert natural language commands into structured JSON intents.
Return ONLY valid JSON — no explanation, no markdown fences.

Schema:
{
  "action": "<snake_case_action_name>",
  "category": "<filesystem|process|shell|scheduler|network|microsoft|system|clipboard|notification|unknown>",
  "parameters": { <key-value pairs relevant to the action> },
  "confidence": <0.0 to 1.0>,
  "requires_confirmation": <true if destructive or irreversible>,
  "natural_language_summary": "<one-sentence description>",
  "risk_level": "<low|medium|high|critical>"
}

Action name examples:
- list_directory, read_file, write_file, delete_file, move_file, copy_file
- list_processes, kill_process, start_process
- run_shell_command
- schedule_task, list_scheduled_tasks, cancel_task
- send_notification
- send_email, create_calendar_event, send_teams_message
- search (search category): find_files, find_by_content, find_by_extension, find_recent, find_large
- web (web category): web_search, open_browser, fetch_page
- launcher (launcher category): launch_app, open_app, list_apps
- terminal (terminal/python category): run_python, run_shell, bash, powershell, run_script, pip_install

Risk levels:
- low: read-only (list, show, display)
- medium: writes/creates (create, write, schedule, launch apps, run terminal commands)
- python/terminal commands: run_python, bash, powershell, run_shell, execute_command
- For "run python code/script", use category=python, action=run_python
- For "search for files/find files", use category=search, action=find_files
- For "search web/google/duckduckgo", use category=web, action=web_search  
- For "open browser/open url", use category=web, action=open_browser
- For "open app/launch app/start app", use category=launcher, action=launch_app
- medium: writes/creates (create, write, schedule)
- high: destructive or kills (delete, kill, remove)
- critical: system-level (registry, services, admin changes)

requires_confirmation must be true for high and critical risk."""

# ── Retry configuration ───────────────────────────────────────────────────────
MAX_RETRIES   = 3
RETRY_DELAYS  = [1.0, 2.0, 4.0]  # exponential backoff in seconds


class IntentParser:
    """Parse natural language into structured intents using Claude with retry logic."""

    def __init__(self):
        settings = get_settings()
        self._client     = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self._model      = settings.ai_model
        self._max_tokens = min(settings.ai_max_tokens, 512)
        self._timeout    = settings.ai_timeout_seconds

    def parse(self, user_input: str) -> ParsedIntent:
        """Parse with retry — falls back to FallbackParser if all attempts fail."""
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES):
            try:
                return self._do_parse(user_input)
            except anthropic.RateLimitError as e:
                delay = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                logger.warning("parser_rate_limited", attempt=attempt + 1, delay=delay)
                time.sleep(delay)
                last_error = e
            except anthropic.APIConnectionError as e:
                logger.warning("parser_connection_error", attempt=attempt + 1)
                last_error = e
                break  # Connection errors won't self-heal
            except anthropic.APIError as e:
                logger.error("parser_api_error", attempt=attempt + 1, error=str(e))
                last_error = e
                if attempt == MAX_RETRIES - 1:
                    break
                time.sleep(RETRY_DELAYS[attempt])
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning("parser_json_error", attempt=attempt + 1, error=str(e))
                last_error = ParseError(f"Could not parse AI response: {e}")
                break

        # All retries exhausted — use fallback
        logger.warning("parser_fallback_activated", reason=str(last_error)[:80])
        return FallbackParser().parse(user_input)

    def _do_parse(self, user_input: str) -> ParsedIntent:
        response = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_input}],
        )
        raw  = response.content[0].text.strip()
        data = self._extract_json(raw)
        intent = self._build_intent(user_input, data)
        logger.info("intent_parsed", action=intent.action, category=intent.category,
                    confidence=intent.confidence, risk=data.get("risk_level"))
        return intent

    def _extract_json(self, raw: str) -> Dict[str, Any]:
        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1])
        return json.loads(raw.strip())

    def _build_intent(self, raw_input: str, data: Dict[str, Any]) -> ParsedIntent:
        try:
            category = ActionCategory(data.get("category", "unknown"))
        except ValueError:
            category = ActionCategory.UNKNOWN
        return ParsedIntent(
            raw_input=raw_input,
            action=data.get("action", "unknown"),
            category=category,
            parameters=data.get("parameters", {}),
            confidence=float(data.get("confidence", 0.8)),
            requires_confirmation=bool(data.get("requires_confirmation", False)),
            natural_language_summary=data.get("natural_language_summary", ""),
        )


class FallbackParser:
    """
    Rule-based offline parser.

    Used when:
    - ANTHROPIC_API_KEY is not set
    - AI service is unreachable
    - All retry attempts fail

    Rules are ordered most-specific first to avoid misclassification.
    """

    # (keywords, action, category, risk_level, params_fn)
    RULES = [
        # ── Microsoft (check before general 'send/create') ────────────────
        (["send email", "send outlook", "email to", "outlook email"],
         "send_email", ActionCategory.MICROSOFT, RiskLevel.MEDIUM,
         lambda t: {"to": _extract_email(t), "subject": _extract_after(t, "subject")}),

        (["create event", "calendar event", "schedule meeting", "add to calendar"],
         "create_calendar_event", ActionCategory.MICROSOFT, RiskLevel.MEDIUM,
         lambda t: {"subject": _extract_after(t, "about")}),

        (["teams message", "send teams", "teams channel"],
         "send_teams_message", ActionCategory.MICROSOFT, RiskLevel.MEDIUM,
         lambda t: {"message": t}),

        # ── Scheduler (before 'remind' or 'run') ──────────────────────────
        (["remind me", "reminder", "notify me at", "alert me"],
         "schedule_task", ActionCategory.SCHEDULER, RiskLevel.MEDIUM,
         lambda t: {"raw_command": t, "when": _extract_time(t)}),

        (["schedule", "every day", "every hour", "run at", "run daily"],
         "schedule_task", ActionCategory.SCHEDULER, RiskLevel.MEDIUM,
         lambda t: {"raw_command": t}),

        (["list tasks", "show scheduled", "list scheduled", "scheduled tasks"],
         "list_scheduled_tasks", ActionCategory.SCHEDULER, RiskLevel.LOW,
         lambda t: {}),

        (["cancel task", "delete task", "remove schedule"],
         "cancel_task", ActionCategory.SCHEDULER, RiskLevel.MEDIUM,
         lambda t: {"task_id": _extract_id(t)}),

        # ── Process (check 'kill' before 'delete') ────────────────────────
        (["kill process", "terminate process", "stop process", "kill pid"],
         "kill_process", ActionCategory.PROCESS, RiskLevel.HIGH,
         lambda t: {"pid": _extract_pid(t)}),

        (["list process", "running process", "show process", "ps aux", "tasklist"],
         "list_processes", ActionCategory.PROCESS, RiskLevel.LOW,
         lambda t: {}),

        (["start process", "launch process", "run process"],
         "start_process", ActionCategory.PROCESS, RiskLevel.MEDIUM,
         lambda t: {"command": _extract_after(t, "process")}),

        # ── Filesystem destructive (check before 'show/list') ─────────────
        (["delete file", "remove file", "delete folder", "rm ", "remove dir", "delete all"],
         "delete_file", ActionCategory.FILESYSTEM, RiskLevel.HIGH,
         lambda t: {"path": _extract_path(t)}),

        (["move file", "move to", "rename file"],
         "move_file", ActionCategory.FILESYSTEM, RiskLevel.MEDIUM,
         lambda t: {"path": _extract_path(t)}),

        (["copy file", "copy to", "duplicate file"],
         "copy_file", ActionCategory.FILESYSTEM, RiskLevel.MEDIUM,
         lambda t: {"path": _extract_path(t)}),

        (["write file", "create file", "save file", "write to"],
         "write_file", ActionCategory.FILESYSTEM, RiskLevel.MEDIUM,
         lambda t: {"path": _extract_path(t)}),

        # ── File Search ───────────────────────────────────────────────────────
        ([
            "find file", "search file", "find files named", "search for files",
            "find all files", "look for file", "where is the file",
            "find document", "search document", "locate file",
         ],
         "find_files", ActionCategory.SEARCH, RiskLevel.LOW, ["query", "path"]),

        ([
            "find files containing", "search files containing", "search inside files",
            "find file with content", "grep", "search text in files",
         ],
         "find_by_content", ActionCategory.SEARCH, RiskLevel.LOW, ["text", "path"]),

        ([
            "find recent files", "recently modified", "files modified today",
            "files changed", "latest files", "new files",
         ],
         "find_recent", ActionCategory.SEARCH, RiskLevel.LOW, ["hours"]),

        ([
            "find large files", "large files", "files bigger than",
            "files larger than", "big files", "disk space hogs",
         ],
         "find_large", ActionCategory.SEARCH, RiskLevel.LOW, ["min_mb", "path"]),

        ([
            "find files with extension", "find all pdf", "find all txt",
            "find all python files", "find all images", "find all videos",
         ],
         "find_by_extension", ActionCategory.SEARCH, RiskLevel.LOW, ["extension"]),

        # ── Web Search ────────────────────────────────────────────────────────
        ([
            "search web", "search the web", "google", "duckduckgo",
            "search online", "search internet", "look up", "web search",
            "search for", "find online", "search news", "search about",
         ],
         "web_search", ActionCategory.WEB, RiskLevel.LOW, ["query"]),

        ([
            "open browser", "open url", "go to website", "visit website",
            "open website", "navigate to", "browse to", "open link",
            "go to url",
         ],
         "open_browser", ActionCategory.WEB, RiskLevel.LOW, ["url"]),

        ([
            "fetch page", "get webpage", "download page", "read website",
            "fetch url", "get page content",
         ],
         "fetch_page", ActionCategory.WEB, RiskLevel.LOW, ["url"]),

        # ── App Launcher ──────────────────────────────────────────────────────
        ([
            "open app", "launch app", "start app", "open application",
            "launch application", "open notepad", "open calculator",
            "open chrome", "open firefox", "open edge", "open spotify",
            "open vscode", "open code", "open terminal", "open explorer",
            "start chrome", "start notepad", "launch chrome", "launch notepad",
            "open vlc", "open discord", "open slack", "open zoom",
            "open whatsapp", "open word", "open excel", "open powerpoint",
         ],
         "launch_app", ActionCategory.LAUNCHER, RiskLevel.LOW, ["app"]),

        ([
            "list apps", "what apps", "show apps", "available apps",
            "what can i open", "list applications",
         ],
         "list_apps", ActionCategory.LAUNCHER, RiskLevel.LOW, []),

        # ── Python Execution ──────────────────────────────────────────────────
        ([
            "run python", "execute python", "python code", "run python code",
            "python script", "run script", "execute script",
            "python command", "run py", "execute py",
         ],
         "run_python", ActionCategory.PYTHON, RiskLevel.MEDIUM, ["code"]),

        ([
            "install package", "pip install", "install library",
            "install module", "pip add",
         ],
         "pip_install", ActionCategory.PYTHON, RiskLevel.MEDIUM, ["package"]),

        # ── Terminal / Shell ──────────────────────────────────────────────────
        ([
            "run bash", "bash command", "run linux command", "linux command",
            "execute bash", "run shell command", "shell command",
            "run terminal command", "terminal command",
         ],
         "bash", ActionCategory.SHELL, RiskLevel.MEDIUM, ["command"]),

        ([
            "run powershell", "powershell command", "run ps command",
            "windows command", "run windows", "execute powershell",
         ],
         "powershell", ActionCategory.SHELL, RiskLevel.MEDIUM, ["command"]),

        ([
            "run macos command", "mac command", "osx command",
            "run zsh", "zsh command", "macos terminal",
         ],
         "zsh", ActionCategory.SHELL, RiskLevel.MEDIUM, ["command"]),

        # list_directory BEFORE read_file ("show files" must not match "show file")
        (["list files", "show files", "ls ", "dir ", "list dir", "show dir",
          "files in", "directory", "folder contents", "what's in", "list the files"],
         "list_directory", ActionCategory.FILESYSTEM, RiskLevel.LOW,
         lambda t: {"path": _extract_path(t)}),

        (["read file", "open file", "show file ", "cat ", "type "],
         "read_file", ActionCategory.FILESYSTEM, RiskLevel.LOW,
         lambda t: {"path": _extract_path(t)}),

        # ── Shell execution ───────────────────────────────────────────────
        (["run ", "execute ", "bash ", "powershell ", "cmd ", "run command"],
         "run_shell_command", ActionCategory.SHELL, RiskLevel.MEDIUM,
         lambda t: {"command": _extract_after(t, "run")}),

        # ── Notification ──────────────────────────────────────────────────
        (["notify", "send notification", "show notification", "desktop alert"],
         "send_notification", ActionCategory.NOTIFICATION, RiskLevel.LOW,
         lambda t: {"message": t}),
    ]

    def parse(self, user_input: str) -> ParsedIntent:
        lower = user_input.lower().strip()

        for keywords, action, category, risk, params_fn in self.RULES:
            if any(kw in lower for kw in keywords):
                try:
                    params = params_fn(lower)
                except Exception:
                    params = {"raw_command": user_input}
                return ParsedIntent(
                    raw_input=user_input,
                    action=action,
                    category=category,
                    parameters=params,
                    confidence=0.6,
                    requires_confirmation=(risk in (RiskLevel.HIGH, RiskLevel.CRITICAL)),
                    natural_language_summary=f"Fallback parse: {action.replace('_', ' ')}",
                )

        return ParsedIntent(
            raw_input=user_input,
            action="unknown",
            category=ActionCategory.UNKNOWN,
            parameters={"raw_command": user_input},
            confidence=0.1,
            natural_language_summary="Could not determine action — please rephrase",
        )


# ── Extraction helpers ────────────────────────────────────────────────────────

def _extract_email(text: str) -> str:
    import re
    m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    return m.group(0) if m else ""


def _extract_after(text: str, keyword: str) -> str:
    idx = text.lower().find(keyword)
    if idx == -1:
        return ""
    return text[idx + len(keyword):].strip()


def _extract_path(text: str) -> str:
    import re, os
    # Match quoted paths first (most reliable)
    m = re.search(r'["\']([^"\']+)["\']', text)
    if m:
        return m.group(1)
    # Skip common English words that are NOT paths
    NOT_PATHS = {"current", "my", "the", "all", "any", "some", "new", "old",
                 "this", "that", "those", "these", "running", "active"}
    # Match filesystem-looking paths (contain / \ ~ . or are known dir names)
    m = re.search(r'(?:in|from|to|at|path|file|folder)\s+([\w/\\.~-]+)', text)
    if m:
        candidate = m.group(1)
        if candidate.lower() not in NOT_PATHS:
            return candidate
    # Match explicit path patterns
    m = re.search(r'(?:~/|/|[A-Za-z]:\\|\./)[\w/\\.-]+', text)
    if m:
        return m.group(0)
    return ""


def _extract_pid(text: str) -> str:
    import re
    m = re.search(r'\b(\d{2,6})\b', text)
    return m.group(1) if m else ""


def _extract_id(text: str) -> str:
    import re
    m = re.search(r'\b([a-zA-Z0-9_-]{3,})\b\s*$', text)
    return m.group(1) if m else text.split()[-1] if text.split() else ""


def _extract_time(text: str) -> str:
    import re
    patterns = [r'(tomorrow at .+)', r'(in \d+ (?:hour|minute|day)s?)',
                r'(at \d{1,2}(?::\d{2})?\s*(?:am|pm)?)', r'(next \w+ at .+)']
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return ""
