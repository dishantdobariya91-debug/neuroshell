"""
Base adapter — all AI framework adapters inherit from this.

Any AI framework (LangChain, CrewAI, AutoGen, OpenAI) that wants to
use NeuroShell for execution implements this interface.

Architecture:
  AI Brain (LLM reasoning)
       ↓
  AI Framework (LangChain / CrewAI / AutoGen)
       ↓
  BaseAdapter.execute()   ← you are here
       ↓
  NeuroShell PipelineOrchestrator
       ↓
  Connect Mode (APIs) + Direct Mode (Browser/SSH/Local)
       ↓
  Real World (Microsoft, Salesforce, Clio, servers, websites)
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AdapterRequest:
    """Standard request from any AI framework to NeuroShell."""
    intent:     str                          # "send email to client"
    plan:       Optional[Dict[str, Any]] = None   # optional pre-built plan
    context:    Dict[str, Any] = field(default_factory=dict)
    dry_run:    bool = False
    user_id:    str = "ai_agent"
    source:     str = "unknown"              # "langchain" | "crewai" | "autogen"


@dataclass
class AdapterResult:
    """Standard result returned to any AI framework."""
    success:     bool
    output:      Dict[str, Any] = field(default_factory=dict)
    error:       str = ""
    mode:        str = ""       # connect | direct | blocked
    connector:   str = ""
    duration_s:  float = 0.0
    evidence:    Dict[str, Any] = field(default_factory=dict)


class BaseAdapter(ABC):
    """
    Base class for all AI framework adapters.

    Usage:
        adapter = LangChainAdapter()
        result  = adapter.execute("send email to client@firm.com subject Update")
    """

    source_name: str = "base"

    def execute(self, intent: str, **kwargs) -> AdapterResult:
        """Execute a natural language command through NeuroShell."""
        req = AdapterRequest(
            intent  = intent,
            context = kwargs.get("context", {}),
            dry_run = kwargs.get("dry_run", False),
            user_id = kwargs.get("user_id", "ai_agent"),
            source  = self.source_name,
        )
        logger.info("adapter_execute", source=self.source_name, intent=intent[:60])
        return self._run(req)

    def execute_plan(self, plan: Dict[str, Any], **kwargs) -> AdapterResult:
        """Execute a pre-built plan (from AI framework planner)."""
        intent = plan.get("intent", plan.get("task", plan.get("description", "")))
        req = AdapterRequest(
            intent  = intent,
            plan    = plan,
            context = kwargs.get("context", {}),
            dry_run = kwargs.get("dry_run", False),
            user_id = kwargs.get("user_id", "ai_agent"),
            source  = self.source_name,
        )
        logger.info("adapter_execute_plan", source=self.source_name, intent=intent[:60])
        return self._run(req)

    def execute_batch(self, tasks: List[str], **kwargs) -> List[AdapterResult]:
        """Execute multiple tasks — used by multi-agent frameworks."""
        results = []
        for task in tasks:
            results.append(self.execute(task, **kwargs))
        return results

    def _run(self, req: AdapterRequest) -> AdapterResult:
        """Core execution — calls NeuroShell pipeline."""
        import time
        from neuroshell.pipeline.pro import PipelineOrchestrator
        from neuroshell.core.enums import ExecutionStatus

        start = time.monotonic()
        try:
            orc    = PipelineOrchestrator(confirm_fn=lambda _: True,
                                           user_id=req.user_id)
            result = orc.run(req.intent, dry_run=req.dry_run)
            meta   = result.metadata or {}

            return AdapterResult(
                success    = result.status == ExecutionStatus.SUCCESS,
                output     = result.output or {},
                error      = result.error or "",
                mode       = meta.get("mode", "unknown"),
                connector  = meta.get("connector", ""),
                duration_s = round(time.monotonic() - start, 3),
                evidence   = meta.get("evidence", {}),
            )
        except Exception as e:
            logger.error("adapter_execute_failed", source=self.source_name, error=str(e))
            return AdapterResult(
                success    = False,
                error      = str(e),
                duration_s = round(time.monotonic() - start, 3),
            )

    # ── Convenience helpers ────────────────────────────────────────────────

    def send_email(self, to: str, subject: str, body: str) -> AdapterResult:
        return self.execute(f"send email to {to} subject {subject} body {body}")

    def find_files(self, pattern: str, path: str = "") -> AdapterResult:
        cmd = f"find files named {pattern}"
        if path:
            cmd += f" in {path}"
        return self.execute(cmd)

    def run_python(self, code: str) -> AdapterResult:
        return self.execute(f"run python code {code}")

    def search_web(self, query: str) -> AdapterResult:
        return self.execute(f"search web for {query}")

    def create_task(self, task_name: str, due_date: str = "") -> AdapterResult:
        cmd = f"clio create task name {task_name}"
        if due_date:
            cmd += f" due {due_date}"
        return self.execute(cmd)
