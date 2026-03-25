"""
/v1/execute — Standard platform API.

This is the single, versioned interface that makes NeuroShell a platform.
Any AI system, agent, or developer can POST here and get execution.

POST /v1/execute
POST /v1/execute/batch
POST /v1/execute/workflow
GET  /v1/capabilities
GET  /v1/health
GET  /v1/trace/{trace_id}
"""
from __future__ import annotations
import uuid, time
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends, Header
from pydantic import BaseModel, Field
from typing import Any, Dict, List, Optional

router = APIRouter(prefix="/v1", tags=["v1 platform api"])


# ── Request / Response models ─────────────────────────────────────────────────

class V1ExecuteRequest(BaseModel):
    intent:  str = Field(..., description="Natural language command")
    context: Dict[str, Any] = Field(default_factory=dict)
    mode:    str = Field("auto", description="auto | connect | direct")
    dry_run: bool = False
    user_id: str = "api_user"
    source:  str = Field("api", description="langchain|crewai|autogen|openai|api")


class V1ExecuteResponse(BaseModel):
    status:     str                    # success | failed | blocked
    trace_id:   str
    mode:       str                    # connect | direct | blocked
    connector:  str = ""
    engine:     str = ""
    result:     Dict[str, Any] = {}
    error:      str = ""
    duration_s: float = 0.0
    timestamp:  str = ""


class V1WorkflowRequest(BaseModel):
    workflow:  str = Field(..., description="client_intake|case_task|server_health|...")
    context:   Dict[str, Any] = Field(default_factory=dict)
    dry_run:   bool = False
    user_id:   str = "api_user"


class V1BatchRequest(BaseModel):
    tasks:   List[str]
    source:  str = "api"
    dry_run: bool = False
    user_id: str = "api_user"


# ── Core execute endpoint ─────────────────────────────────────────────────────

@router.post("/execute", response_model=V1ExecuteResponse)
async def v1_execute(req: V1ExecuteRequest):
    """
    Standard execution endpoint.
    Accepts natural language intent, returns structured result with trace_id.
    """
    trace_id = str(uuid.uuid4())
    start    = time.monotonic()

    try:
        from neuroshell.pipeline.pro import PipelineOrchestrator
        from neuroshell.core.enums import ExecutionStatus

        orc    = PipelineOrchestrator(confirm_fn=lambda _: True, user_id=req.user_id)
        result = orc.run(req.intent, dry_run=req.dry_run)

        meta   = result.metadata or {}
        status = "success" if result.status == ExecutionStatus.SUCCESS else \
                 "blocked"  if result.status == ExecutionStatus.BLOCKED  else "failed"

        resp = V1ExecuteResponse(
            status     = status,
            trace_id   = trace_id,
            mode       = meta.get("mode", "unknown"),
            connector  = meta.get("connector", ""),
            engine     = meta.get("engine", ""),
            result     = result.output or {},
            error      = result.error or "",
            duration_s = round(time.monotonic() - start, 3),
            timestamp  = datetime.now(timezone.utc).isoformat(),
        )

        # Store in trace store for /v1/trace/{trace_id}
        _trace_store[trace_id] = resp.dict()
        return resp

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/execute/batch")
async def v1_execute_batch(req: V1BatchRequest):
    """Execute multiple tasks, return list of results."""
    results = []
    for task in req.tasks:
        sub_req = V1ExecuteRequest(
            intent  = task,
            source  = req.source,
            dry_run = req.dry_run,
            user_id = req.user_id,
        )
        try:
            r = await v1_execute(sub_req)
            results.append(r.dict())
        except Exception as e:
            results.append({"status": "failed", "error": str(e), "intent": task})
    return {"total": len(results),
            "success": sum(1 for r in results if r.get("status") == "success"),
            "results": results}


@router.post("/execute/workflow")
async def v1_execute_workflow(req: V1WorkflowRequest):
    """Run a named workflow with context."""
    try:
        from neuroshell.workflows.legal import LEGAL_WORKFLOWS
        from neuroshell.workflows.it_ops import IT_WORKFLOWS
        from neuroshell.workflows.email_automation import EMAIL_WORKFLOWS

        all_wf = {**LEGAL_WORKFLOWS, **IT_WORKFLOWS, **EMAIL_WORKFLOWS}
        cls    = all_wf.get(req.workflow)
        if not cls:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown workflow '{req.workflow}'. Available: {list(all_wf.keys())}"
            )
        result = cls().run(req.context, dry_run=req.dry_run)
        return {
            "workflow":     result.name,
            "status":       "success" if result.success else "failed",
            "steps_run":    result.steps_run,
            "steps_ok":     result.steps_ok,
            "steps_failed": result.steps_failed,
            "errors":       result.errors,
            "outputs":      result.outputs,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/capabilities")
async def v1_capabilities():
    """List all available connectors, direct engines, workflows, and plugins."""
    try:
        from neuroshell.connectors.registry import list_names
        from neuroshell.workflows.legal import LEGAL_WORKFLOWS
        from neuroshell.workflows.it_ops import IT_WORKFLOWS
        from neuroshell.workflows.email_automation import EMAIL_WORKFLOWS
        from neuroshell.plugins.registry import list_plugins

        return {
            "api_version":  "v1",
            "platform":     "NeuroShell",
            "connectors":   list_names(),
            "direct_modes": ["browser", "ssh", "local"],
            "workflows":    list({**LEGAL_WORKFLOWS, **IT_WORKFLOWS, **EMAIL_WORKFLOWS}.keys()),
            "plugins":      list_plugins(),
            "adapters":     ["langchain", "crewai", "autogen", "openai"],
            "execution_modes": {
                "connect": "Official API connectors (Microsoft, Gmail, Clio, Salesforce)",
                "direct":  "Browser/SSH/Local automation",
                "auto":    "Router selects best mode automatically",
            },
        }
    except Exception as e:
        return {"error": str(e), "api_version": "v1"}


@router.get("/health")
async def v1_health():
    """Platform health check."""
    from neuroshell.connectors.registry import list_names
    return {
        "status":      "ok",
        "version":     "v15",
        "timestamp":   datetime.now(timezone.utc).isoformat(),
        "connectors":  len(list_names()),
    }


@router.get("/trace/{trace_id}")
async def v1_trace(trace_id: str):
    """Retrieve execution trace by ID."""
    trace = _trace_store.get(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail=f"Trace '{trace_id}' not found")
    return trace


# In-memory trace store (use Redis in production)
_trace_store: Dict[str, Any] = {}
