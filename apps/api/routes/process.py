"""
/api/v1/process — the main command execution endpoint.

POST /api/v1/process/run          — run a command (sync or async via Celery)
GET  /api/v1/process/task/{id}    — poll Celery task status
GET  /api/v1/process/history      — recent executions for current user
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, Field

from apps.api.deps import AuthRequired, CurrentUser
from neuroshell.core.enums import ExecutionClass
from neuroshell.core.models import ApiResponse

router = APIRouter()


class RunRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=2000, description="Natural language command")
    async_exec: bool  = Field(False, description="Force async Celery execution")
    timeout: int      = Field(60,   ge=1, le=300, description="Execution timeout in seconds")


class RunResponse(BaseModel):
    result_id:  Optional[str] = None
    task_id:    Optional[str] = None   # Celery task ID if async
    status:     str
    output:     Optional[object] = None
    error:      Optional[str]    = None
    duration_s: float = 0.0
    async_mode: bool  = False


@router.post("/run", response_model=ApiResponse)
async def run_command(
    body:    RunRequest,
    request: Request,
    user:    CurrentUser,
):
    """
    Execute a natural language command through the full NeuroShell pipeline.

    - FAST/NORMAL class commands run synchronously and return results immediately.
    - SLOW class commands are dispatched to Celery unless async_exec=False.
    """
    from neuroshell.pipeline.pro import PipelineOrchestrator
    from neuroshell.pipeline.parser import IntentParser, FallbackParser
    from neuroshell.pipeline.planner import Planner
    from neuroshell.core.config import get_settings

    settings = get_settings()

    # Quick pre-check: classify the request
    parser  = IntentParser() if settings.anthropic_api_key else FallbackParser()
    intent  = parser.parse(body.command)
    plan    = Planner().plan(intent)

    # Route SLOW commands to Celery
    if plan.execution_class == ExecutionClass.SLOW or body.async_exec:
        from neuroshell.workers.execution_tasks import run_background_execution
        task = run_background_execution.delay(
            raw_input=body.command,
            user_id=user.id if user else "anonymous",
        )
        return ApiResponse(
            success=True,
            data=RunResponse(
                task_id=task.id,
                status="queued",
                async_mode=True,
            ).model_dump(),
        )

    # Run synchronously
    perms = set(user.permissions) if user else None
    orchestrator = PipelineOrchestrator(user_permissions=perms)
    result       = orchestrator.run(body.command)

    # Fire audit in background
    async def _audit():
        from neuroshell.services.audit_service import AuditService
        await AuditService().record_execution(
            plan, result,
            user_id=user.id if user else None,
            ip_address=request.client.host if request.client else None,
        )

    import asyncio
    asyncio.create_task(_audit())

    return ApiResponse(
        success=result.success,
        data=RunResponse(
            result_id=result.id,
            status=result.status,
            output=result.output,
            error=result.error,
            duration_s=result.duration_seconds,
        ).model_dump(),
        error=result.error,
    )


@router.get("/task/{task_id}", response_model=ApiResponse)
async def get_task_status(task_id: str, user: CurrentUser):
    """Poll the status of an async Celery task."""
    from neuroshell.workers.celery_app import celery_app
    task = celery_app.AsyncResult(task_id)
    return ApiResponse(
        success=True,
        data={
            "task_id": task_id,
            "state":   task.state,
            "result":  task.result if task.ready() else None,
        },
    )


@router.get("/history", response_model=ApiResponse)
async def get_history(user: AuthRequired, limit: int = 20):
    """Return recent execution history for the authenticated user."""
    from neuroshell.services.audit_service import AuditService
    records = await AuditService().get_recent(user.id, limit=limit)
    return ApiResponse(success=True, data={"records": records})


@router.get("/stats", response_model=ApiResponse)
async def get_stats(user: AuthRequired):
    """Return execution statistics for the authenticated user."""
    from neuroshell.services.audit_service import AuditService
    stats = await AuditService().get_stats(user.id)
    return ApiResponse(success=True, data=stats)


@router.get("/history/{execution_id}", response_model=ApiResponse)
async def get_execution_detail(execution_id: str, user: AuthRequired):
    """Get details of a specific execution."""
    from neuroshell.services.audit_service import AuditService
    record = await AuditService().get_by_id(execution_id)
    if not record:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Execution not found")
    return ApiResponse(success=True, data=record)


@router.get("/export/csv", response_model=None)
async def export_history_csv(user: AuthRequired, limit: int = 1000):
    """Export execution history as CSV."""
    from fastapi.responses import PlainTextResponse
    from neuroshell.services.audit_service import AuditService
    csv_content = await AuditService().export_csv(user.id, limit=limit)
    return PlainTextResponse(content=csv_content,
                             media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=neuroshell_history.csv"})
