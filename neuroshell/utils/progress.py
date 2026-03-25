"""
Execution transparency — shows each pipeline stage in real time.

Builds user trust by making the safety pipeline visible:

  ✔ Parsed intent: list_directory (confidence 94%)
  ✔ PBAC check: allowed (low risk)
  ✔ NeuroPause: 0.0s (fast path)
  ✔ Governance: G=0.87 ✓ permit
  ⟳ Executing…
  ✔ Completed in 0.12s
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Generator, Optional

from rich.console import Console
from rich.live import Live
from rich.text import Text
from rich.spinner import Spinner
from rich.table import Table

_console = Console(stderr=False)

STAGE_ICONS = {
    "pending":  ("⊙", "dim"),
    "running":  ("⟳", "cyan"),
    "ok":       ("✔", "green"),
    "warn":     ("⚠", "yellow"),
    "blocked":  ("⊘", "yellow"),
    "failed":   ("✗", "red"),
    "skipped":  ("→", "dim"),
}

# Human-readable stage names (shown in verbose mode)
STAGE_LABELS = {
    "parse":       "Command understood",
    "plan":        "Execution plan ready",
    "route":       "Mode selected",
    "policy":      "Safety policy checked",
    "pbac":        "Permissions verified",
    "confirm":     "Confirmation received",
    "neuropause":  "Safety delay applied",
    "execute":     "Executing action",
}


class PipelineProgress:
    """
    Live-rendering pipeline stage tracker.

    Usage:
        with PipelineProgress() as p:
            p.start("parse", "Parsing intent…")
            intent = parser.parse(command)
            p.done("parse", f"list_directory ({intent.confidence:.0%})")

            p.start("pbac", "Checking permissions…")
            ...
    """

    def __init__(self, verbose: bool = False):
        self._verbose = verbose
        self._stages: list[dict] = []
        self._live:  Optional[Live] = None
        self._start_time = time.monotonic()

    def __enter__(self) -> "PipelineProgress":
        if self._verbose:
            self._live = Live(self._render(), console=_console,
                              refresh_per_second=8, transient=False)
            self._live.__enter__()
        return self

    def __exit__(self, *_):
        if self._live:
            self._live.__exit__(*_)

    def start(self, stage_id: str, label: str) -> None:
        self._stages.append({"id": stage_id, "label": label,
                              "status": "running", "detail": ""})
        self._refresh()

    def done(self, stage_id: str, detail: str = "",
             status: str = "ok") -> None:
        for s in self._stages:
            if s["id"] == stage_id:
                s["status"] = status
                s["detail"] = detail
        self._refresh()

    def skip(self, stage_id: str, reason: str = "") -> None:
        self.done(stage_id, reason, status="skipped")

    def blocked(self, stage_id: str, reason: str = "") -> None:
        self.done(stage_id, reason, status="blocked")

    def fail(self, stage_id: str, reason: str = "") -> None:
        self.done(stage_id, reason, status="failed")

    def print_summary(self, final_status: str, duration: float) -> None:
        """Print a compact one-line summary after execution."""
        if not self._verbose:
            return
        color = "green" if final_status == "success" else \
                "yellow" if final_status == "blocked" else "red"
        icon  = "✔" if final_status == "success" else \
                "⊘" if final_status == "blocked" else "✗"
        _console.print(
            f"[{color}]{icon} {final_status.upper()}[/{color}] "
            f"[dim]in {duration:.2f}s[/dim]"
        )

    def _render(self) -> Table:
        t = Table.grid(padding=(0, 1))
        t.add_column(width=2); t.add_column(); t.add_column(style="dim")
        for s in self._stages:
            icon, style = STAGE_ICONS.get(s["status"], ("?", "white"))
            t.add_row(
                f"[{style}]{icon}[/{style}]",
                f"[{style}]{s['label']}[/{style}]",
                s.get("detail", ""),
            )
        return t

    def _refresh(self) -> None:
        if self._live:
            self._live.update(self._render())


@contextmanager
def execution_trace(command: str, verbose: bool = False) -> Generator[PipelineProgress, None, None]:
    """
    Context manager that wraps a full pipeline execution with live progress.

    Example:
        with execution_trace(command, verbose=args.verbose) as prog:
            prog.start("parse", "Parsing intent…")
            ...
    """
    prog = PipelineProgress(verbose=verbose)
    with prog:
        yield prog
