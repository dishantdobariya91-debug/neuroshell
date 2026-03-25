"""Core Pydantic models shared across the NeuroShell system."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from neuroshell.core.enums import (
    ActionCategory,
    ExecutionClass,
    ExecutionStatus,
    PauseReason,
    Platform,
    RiskLevel,
)


# ── Intent / Parsing ──────────────────────────────────────────────────────────

class ParsedIntent(BaseModel):
    """Output of the AI parser — structured representation of user input."""
    raw_input: str
    action: str                             # e.g. "list_directory", "kill_process"
    category: ActionCategory = ActionCategory.UNKNOWN
    parameters: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)
    requires_confirmation: bool = False
    natural_language_summary: str = ""


class ExecutionPlan(BaseModel):
    """Output of the planner — what will actually run."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    intent: ParsedIntent
    capability: str                         # e.g. "filesystem", "process"
    method: str                             # e.g. "list_directory"
    args: Dict[str, Any] = Field(default_factory=dict)
    execution_class: ExecutionClass = ExecutionClass.NORMAL
    risk_level: RiskLevel = RiskLevel.LOW
    estimated_duration_seconds: float = 1.0
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ── Safety / Policy ───────────────────────────────────────────────────────────

class PBACDecision(BaseModel):
    """Permission-Based Access Control decision."""
    allowed: bool
    reason: str = ""
    required_permissions: List[str] = Field(default_factory=list)
    missing_permissions: List[str] = Field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.LOW


class NeuroPauseGate(BaseModel):
    """NeuroPause timing gate result."""
    should_pause: bool
    delay_seconds: float = 0.0
    reason: Optional[PauseReason] = None
    message: str = ""
    require_explicit_confirm: bool = False


class PolicyDecision(BaseModel):
    """Policy engine output."""
    allowed: bool
    blocked_reason: str = ""
    warnings: List[str] = Field(default_factory=list)
    requires_audit: bool = False


# ── Execution ─────────────────────────────────────────────────────────────────

class ExecutionResult(BaseModel):
    """Final result returned to the user."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    plan_id: str
    status: ExecutionStatus
    output: Any = None
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    duration_seconds: float = 0.0
    platform: Platform = Platform.UNKNOWN
    error: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    executed_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def success(self) -> bool:
        return self.status == ExecutionStatus.SUCCESS


# ── Shell ─────────────────────────────────────────────────────────────────────

class ShellResult(BaseModel):
    stdout: str
    stderr: str
    exit_code: int
    duration_seconds: float = 0.0

    @property
    def success(self) -> bool:
        return self.exit_code == 0


# ── Process ───────────────────────────────────────────────────────────────────

class ProcessInfo(BaseModel):
    pid: int
    name: str
    status: str
    cpu_percent: float = 0.0
    memory_mb: float = 0.0
    username: Optional[str] = None
    cmdline: List[str] = Field(default_factory=list)


# ── File System ───────────────────────────────────────────────────────────────

class FileEntry(BaseModel):
    name: str
    path: str
    is_dir: bool
    size_bytes: int = 0
    modified_at: Optional[datetime] = None
    permissions: str = ""


# ── Scheduling ────────────────────────────────────────────────────────────────

class ScheduledTask(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    command: str
    when_iso: str                   # ISO 8601 or cron expression
    platform_job_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    active: bool = True


# ── API / Cloud ───────────────────────────────────────────────────────────────

class UserInfo(BaseModel):
    id: str
    email: str
    display_name: str = ""
    permissions: List[str] = Field(default_factory=list)
    is_active: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ApiResponse(BaseModel):
    success: bool
    data: Any = None
    error: Optional[str] = None
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
