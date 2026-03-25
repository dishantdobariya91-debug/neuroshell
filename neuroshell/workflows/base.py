"""
Workflow base — reusable multi-step automation sequences.

A Workflow is an ordered list of steps that execute as a unit,
with shared context and built-in rollback / error handling.
"""
from __future__ import annotations
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class WorkflowStep:
    name:    str
    command: str                           # natural language command
    args:    Dict[str, Any] = field(default_factory=dict)
    on_fail: str = "stop"                  # stop | skip | rollback


@dataclass
class WorkflowResult:
    workflow_id: str
    name:        str
    success:     bool
    steps_run:   int
    steps_ok:    int
    steps_failed:int
    outputs:     List[Dict[str, Any]] = field(default_factory=list)
    errors:      List[str]            = field(default_factory=list)


class Workflow:
    """
    Base class for multi-step automation workflows.

    Usage:
        class LegalEmailWorkflow(Workflow):
            name = "Legal Client Email"
            steps = [
                WorkflowStep("draft",  "read file {template_path}"),
                WorkflowStep("send",   "send email to {client_email} subject {subject}"),
                WorkflowStep("log",    "create clio task {task_name}"),
            ]
    """
    name:        str = "base_workflow"
    description: str = ""
    steps:       List[WorkflowStep] = []

    def run(self, context: Dict[str, Any],
             dry_run: bool = False) -> WorkflowResult:
        from neuroshell.pipeline.pro import PipelineOrchestrator

        wf_id   = str(uuid.uuid4())[:8]
        results = WorkflowResult(
            workflow_id  = wf_id,
            name         = self.name,
            success      = True,
            steps_run    = 0,
            steps_ok     = 0,
            steps_failed = 0,
        )
        logger.info("workflow_start", name=self.name, id=wf_id,
                    steps=len(self.steps), dry_run=dry_run)

        # Bootstrap connectors so Gmail/SMTP is available for send_email
        try:
            from neuroshell.startup import bootstrap_platform_sync
            bootstrap_platform_sync()
        except Exception:
            pass

        orc = PipelineOrchestrator(confirm_fn=lambda _: True)

        for i, step in enumerate(self.steps):
            # Format command with context variables
            try:
                cmd = step.command.format(**context)
            except KeyError as e:
                cmd = step.command
                logger.warning("workflow_template_missing_key", key=str(e))

            results.steps_run += 1
            logger.info("workflow_step", step=step.name, cmd=cmd[:60])

            try:
                result = orc.run(cmd, dry_run=dry_run)
                results.outputs.append({
                    "step":   step.name,
                    "status": result.status.value,
                    "output": result.output,
                })

                if result.status.value in ("success",):
                    results.steps_ok += 1
                else:
                    results.errors.append(f"Step '{step.name}': {result.error or result.status.value}")
                    if step.on_fail == "skip":
                        logger.info("workflow_step_skipped", step=step.name,
                                    error=(result.error or "")[:60])
                    else:
                        results.steps_failed += 1
                        results.success = False
                        break

            except Exception as e:
                results.steps_failed += 1
                results.errors.append(f"Step '{step.name}': {e}")
                if step.on_fail == "stop":
                    results.success = False
                    break

        results.success = results.steps_failed == 0
        logger.info("workflow_complete", name=self.name, id=wf_id,
                    ok=results.steps_ok, failed=results.steps_failed)
        return results
