"""
NeuroShell Python SDK — official client.

Usage (local — no server needed):
    from neuroshell.sdk.python.client import NeuroShell

    ns = NeuroShell()
    result = ns.execute("send email to client@firm.com subject Update")
    print(result.success, result.output)

Usage (remote — against a running NeuroShell API):
    ns = NeuroShell(api_url="http://localhost:8000", api_key="your-key")
    result = ns.execute("send email to client@firm.com")

Fluent workflow builder:
    result = (
        ns.workflow("client_intake")
          .set("client_email", "john@firm.com")
          .set("client_name", "John Smith")
          .set("matter_type", "immigration")
          .run()
    )
"""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


class ExecuteResult:
    """Returned by every SDK call."""
    def __init__(self, data: dict):
        self.success    = data.get("status") == "success" or data.get("success") is True
        self.output     = data.get("result") or data.get("output") or {}
        self.error      = data.get("error") or ""
        self.mode       = data.get("mode") or ""
        self.connector  = data.get("connector") or ""
        self.trace_id   = data.get("trace_id") or ""
        self.duration_s = float(data.get("duration_s") or 0.0)

    def __bool__(self) -> bool:
        return bool(self.success)

    def __repr__(self):
        s = "✓" if self.success else "✗"
        return f"ExecuteResult({s} mode={self.mode} connector={self.connector} {self.duration_s}s)"


class WorkflowBuilder:
    """Fluent workflow builder returned by ns.workflow()."""

    def __init__(self, client: "NeuroShell", workflow_name: str):
        self._client = client
        self._name   = workflow_name
        self._ctx:    Dict[str, Any] = {}
        self._dry_run = False

    def set(self, key: str, value: Any) -> "WorkflowBuilder":
        self._ctx[key] = value
        return self

    def context(self, ctx: Dict[str, Any]) -> "WorkflowBuilder":
        self._ctx.update(ctx)
        return self

    def dry_run(self, flag: bool = True) -> "WorkflowBuilder":
        self._dry_run = flag
        return self

    def run(self) -> ExecuteResult:
        return self._client.run_workflow(
            self._name, self._ctx, dry_run=self._dry_run
        )


class BatchBuilder:
    """Fluent batch execution builder."""

    def __init__(self, client: "NeuroShell"):
        self._client  = client
        self._tasks:  List[str] = []
        self._dry_run = False

    def add(self, *tasks: str) -> "BatchBuilder":
        self._tasks.extend(tasks)
        return self

    def dry_run(self, flag: bool = True) -> "BatchBuilder":
        self._dry_run = flag
        return self

    def run(self) -> List[ExecuteResult]:
        return self._client.execute_batch(self._tasks, dry_run=self._dry_run)


class NeuroShell:
    """
    NeuroShell Python SDK client.

    Two modes:
      - local:  runs directly in-process (no server needed)
      - remote: POSTs to a running NeuroShell API server
    """

    def __init__(
        self,
        api_url:  Optional[str] = None,
        api_key:  Optional[str] = None,
        user_id:  str = "sdk_user",
        verbose:  bool = False,
    ):
        self._api_url = api_url or os.environ.get("NEUROSHELL_API_URL", "")
        self._api_key = api_key or os.environ.get("NEUROSHELL_API_KEY", "")
        self._user_id = user_id
        self._verbose = verbose
        self._mode    = "remote" if self._api_url else "local"
        logger.info("neuroshell_sdk_init", mode=self._mode, user=user_id)

    # ── Core execute ───────────────────────────────────────────────────────

    def execute(self, intent: str, dry_run: bool = False,
                 context: Optional[Dict] = None) -> ExecuteResult:
        """Execute any natural language command."""
        if self._mode == "remote":
            return self._remote_execute(intent, dry_run=dry_run, context=context or {})
        return self._local_execute(intent, dry_run=dry_run)

    def __call__(self, intent: str, **kwargs) -> ExecuteResult:
        """Allow ns("send email...") shorthand."""
        return self.execute(intent, **kwargs)

    # ── Fluent builders ────────────────────────────────────────────────────

    def workflow(self, name: str) -> WorkflowBuilder:
        """Start a fluent workflow builder."""
        return WorkflowBuilder(self, name)

    def batch(self) -> BatchBuilder:
        """Start a fluent batch builder."""
        return BatchBuilder(self)

    # ── Convenience methods ────────────────────────────────────────────────

    def send_email(self, to: str, subject: str, body: str) -> ExecuteResult:
        return self.execute(f"send email to {to} subject {subject} body {body}")

    def find_files(self, pattern: str, path: str = "") -> ExecuteResult:
        cmd = f"find files named {pattern}"
        if path:
            cmd += f" in {path}"
        return self.execute(cmd)

    def run_python(self, code: str) -> ExecuteResult:
        return self.execute(f"run python code {code}")

    def search_web(self, query: str) -> ExecuteResult:
        return self.execute(f"search web for {query}")

    def open_app(self, app: str) -> ExecuteResult:
        return self.execute(f"open {app}")

    def run_workflow(self, name: str, context: Dict[str, Any],
                      dry_run: bool = False) -> ExecuteResult:
        if self._mode == "remote":
            return self._remote_workflow(name, context, dry_run)
        return self._local_workflow(name, context, dry_run)

    def execute_batch(self, tasks: List[str],
                       dry_run: bool = False) -> List[ExecuteResult]:
        return [self.execute(t, dry_run=dry_run) for t in tasks]

    def capabilities(self) -> Dict[str, Any]:
        if self._mode == "remote":
            return self._remote_get("/v1/capabilities")
        try:
            from neuroshell.connectors.registry import list_names
            from neuroshell.workflows.legal import LEGAL_WORKFLOWS
            from neuroshell.workflows.it_ops import IT_WORKFLOWS
            from neuroshell.plugins.registry import list_plugins
            return {
                "connectors":   list_names(),
                "workflows":    list({**LEGAL_WORKFLOWS, **IT_WORKFLOWS}.keys()),
                "plugins":      list_plugins(),
                "direct_modes": ["browser", "ssh", "local"],
            }
        except Exception as e:
            return {"error": str(e)}

    def health(self) -> Dict[str, Any]:
        if self._mode == "remote":
            return self._remote_get("/v1/health")
        return {"status": "ok", "mode": "local"}

    # ── Local execution ────────────────────────────────────────────────────

    def _local_execute(self, intent: str, dry_run: bool = False) -> ExecuteResult:
        import time
        from neuroshell.pipeline.pro import PipelineOrchestrator
        from neuroshell.core.enums import ExecutionStatus
        import uuid

        start = time.monotonic()
        try:
            orc    = PipelineOrchestrator(confirm_fn=lambda _: True,
                                           user_id=self._user_id,
                                           verbose=self._verbose)
            result = orc.run(intent, dry_run=dry_run)
            meta   = result.metadata or {}
            return ExecuteResult({
                "success":    result.status == ExecutionStatus.SUCCESS,
                "output":     result.output or {},
                "error":      result.error or "",
                "mode":       meta.get("mode", "direct"),
                "connector":  meta.get("connector", ""),
                "trace_id":   str(uuid.uuid4())[:12],
                "duration_s": round(time.monotonic() - start, 3),
            })
        except Exception as e:
            return ExecuteResult({"success": False, "error": str(e),
                                   "duration_s": round(time.monotonic()-start, 3)})

    def _local_workflow(self, name: str, context: Dict,
                         dry_run: bool) -> ExecuteResult:
        import time
        start = time.monotonic()
        try:
            from neuroshell.workflows.legal import LEGAL_WORKFLOWS
            from neuroshell.workflows.it_ops import IT_WORKFLOWS
            from neuroshell.workflows.email_automation import EMAIL_WORKFLOWS
            all_wf = {**LEGAL_WORKFLOWS, **IT_WORKFLOWS, **EMAIL_WORKFLOWS}
            cls    = all_wf.get(name)
            if not cls:
                return ExecuteResult({"success": False, "error": f"Unknown workflow: {name}. Available: {list(all_wf.keys())}"})
            result = cls().run(context, dry_run=dry_run)
            return ExecuteResult({
                "success":    result.success,
                "output":     {"steps_ok": result.steps_ok,
                               "steps_run": result.steps_run,
                               "outputs":   result.outputs},
                "error":      "; ".join(result.errors),
                "mode":       "workflow",
                "duration_s": round(time.monotonic()-start, 3),
            })
        except Exception as e:
            return ExecuteResult({"success": False, "error": str(e)})

    # ── Remote execution ───────────────────────────────────────────────────

    def _remote_execute(self, intent: str, dry_run: bool = False,
                         context: Optional[Dict] = None) -> ExecuteResult:
        try:
            import urllib.request, urllib.error, json
            payload = json.dumps({"intent": intent, "dry_run": dry_run,
                                   "context": context or {}, "user_id": self._user_id,
                                   "source": "python_sdk"}).encode()
            headers = {"Content-Type": "application/json"}
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            req  = urllib.request.Request(f"{self._api_url}/v1/execute",
                                           data=payload, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
            return ExecuteResult({
                "success":    data.get("status") == "success",
                "output":     data.get("result", {}),
                "error":      data.get("error", ""),
                "mode":       data.get("mode", ""),
                "connector":  data.get("connector", ""),
                "trace_id":   data.get("trace_id", ""),
                "duration_s": data.get("duration_s", 0.0),
            })
        except Exception as e:
            return ExecuteResult({"success": False, "error": f"Remote call failed: {e}"})

    def _remote_workflow(self, name: str, context: Dict,
                          dry_run: bool) -> ExecuteResult:
        try:
            import urllib.request, json
            payload = json.dumps({"workflow": name, "context": context,
                                   "dry_run": dry_run}).encode()
            headers = {"Content-Type": "application/json"}
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            req = urllib.request.Request(f"{self._api_url}/v1/execute/workflow",
                                          data=payload, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())
            return ExecuteResult({
                "success": data.get("status") == "success",
                "output":  data,
                "mode":    "workflow",
            })
        except Exception as e:
            return ExecuteResult({"success": False, "error": str(e)})

    def _remote_get(self, path: str) -> Dict[str, Any]:
        try:
            import urllib.request, json
            headers = {}
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            req = urllib.request.Request(f"{self._api_url}{path}", headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read())
        except Exception as e:
            return {"error": str(e)}
