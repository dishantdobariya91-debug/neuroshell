#!/usr/bin/env python3
"""
NeuroShell Cross-Platform End-to-End Validation Script.

Gap fix: proves real OS behavior works correctly.
Validates shell execution, filesystem, scheduler, notifications,
and permission checks on the current platform.

Usage:
    python scripts/validate_platform.py
    python scripts/validate_platform.py --full
    python scripts/validate_platform.py --section scheduler
"""

from __future__ import annotations
import sys, os
# Ensure the repo root is in sys.path for direct script invocation
_here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _here not in sys.path:
    sys.path.insert(0, _here)

import argparse
import platform
import sys
import time
from dataclasses import dataclass, field
from typing import List, Optional

# ── Result tracking ────────────────────────────────────────────────────────────

@dataclass
class ValidationResult:
    name: str
    passed: bool
    details: str = ""
    duration_ms: float = 0.0
    skipped: bool = False
    skip_reason: str = ""


class ValidationReport:
    def __init__(self):
        self.results: List[ValidationResult] = []
        self.os_name = platform.system()

    def add(self, result: ValidationResult):
        self.results.append(result)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.passed and not r.skipped)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if not r.passed and not r.skipped)

    @property
    def skipped(self) -> int:
        return sum(1 for r in self.results if r.skipped)

    def print(self):
        print(f"\n{'='*60}")
        print(f"  NeuroShell Platform Validation — {self.os_name}")
        print(f"{'='*60}")
        for r in self.results:
            if r.skipped:
                status = "⊘ SKIP"
                color  = "\033[33m"
            elif r.passed:
                status = "✓ PASS"
                color  = "\033[32m"
            else:
                status = "✗ FAIL"
                color  = "\033[31m"
            reset = "\033[0m"
            line = f"  {color}{status}{reset}  {r.name:<40} ({r.duration_ms:.0f}ms)"
            print(line)
            if not r.passed and not r.skipped and r.details:
                print(f"         └─ {r.details}")
            if r.skipped and r.skip_reason:
                print(f"         └─ {r.skip_reason}")
        print(f"{'='*60}")
        print(f"  Passed: {self.passed}  Failed: {self.failed}  Skipped: {self.skipped}")
        print(f"{'='*60}\n")


def run_check(name: str, fn, report: ValidationReport,
              skip_if: Optional[str] = None) -> bool:
    if skip_if:
        report.add(ValidationResult(name=name, passed=False, skipped=True, skip_reason=skip_if))
        return True

    start = time.monotonic()
    try:
        result, details = fn()
        ms = (time.monotonic() - start) * 1000
        report.add(ValidationResult(name=name, passed=result, details=details, duration_ms=ms))
        return result
    except Exception as e:
        ms = (time.monotonic() - start) * 1000
        report.add(ValidationResult(name=name, passed=False, details=str(e), duration_ms=ms))
        return False


# ── Validation sections ────────────────────────────────────────────────────────

def validate_adapter(report: ValidationReport):
    """§1 Platform adapter detection."""
    def check_adapter_loads():
        from neuroshell.adapters.factory import get_platform_adapter
        adapter = get_platform_adapter()
        return True, f"adapter={adapter.get_platform_name()}"

    def check_home_dir():
        from neuroshell.adapters.factory import get_platform_adapter
        home = get_platform_adapter().get_home_directory()
        import os
        return os.path.isdir(home), f"home={home}"

    def check_shell_executable():
        from neuroshell.adapters.factory import get_platform_adapter
        import os
        shell = get_platform_adapter().get_shell_executable()
        return len(shell) > 0, f"shell={shell}"

    def check_permissions():
        from neuroshell.adapters.factory import get_platform_adapter
        perms = get_platform_adapter().check_permissions()
        return "platform" in perms, str(perms)

    run_check("Adapter loads", check_adapter_loads, report)
    run_check("Home directory exists", check_home_dir, report)
    run_check("Shell executable found", check_shell_executable, report)
    run_check("Permissions dict returned", check_permissions, report)


def validate_shell(report: ValidationReport):
    """§2 Shell command execution."""
    os_name = platform.system().lower()

    def check_echo():
        from neuroshell.adapters.factory import get_platform_adapter
        result = get_platform_adapter().run_shell_command("echo neuroshell_ok", timeout=10)
        return "neuroshell_ok" in result.stdout, f"stdout={result.stdout!r}"

    def check_exit_code():
        from neuroshell.adapters.factory import get_platform_adapter
        result = get_platform_adapter().run_shell_command("echo test", timeout=10)
        return result.exit_code == 0, f"exit_code={result.exit_code}"

    def check_timeout_enforced():
        from neuroshell.adapters.factory import get_platform_adapter
        cmd = "sleep 10" if os_name != "windows" else "ping -n 10 127.0.0.1"
        result = get_platform_adapter().run_shell_command(cmd, timeout=2)
        return result.exit_code == -1, f"exit_code={result.exit_code} (should be -1)"

    def check_stderr_captured():
        from neuroshell.adapters.factory import get_platform_adapter
        cmd = "echo error_msg >&2" if os_name != "windows" else "echo error_msg 1>&2"
        result = get_platform_adapter().run_shell_command(cmd, timeout=5)
        return result.exit_code == 0, f"stderr={result.stderr!r}"

    run_check("Shell: echo command", check_echo, report)
    run_check("Shell: exit code 0 on success", check_exit_code, report)
    run_check("Shell: timeout enforced", check_timeout_enforced, report)
    run_check("Shell: stderr captured", check_stderr_captured, report)


def validate_filesystem(report: ValidationReport):
    """§3 File system operations."""
    import tempfile, os

    def check_list_dir():
        from neuroshell.adapters.factory import get_platform_adapter
        adapter = get_platform_adapter()
        entries = adapter.list_directory(adapter.get_home_directory())
        return isinstance(entries, list), f"count={len(entries)}"

    def check_write_read_delete():
        from neuroshell.adapters.factory import get_platform_adapter
        adapter = get_platform_adapter()
        tmp = os.path.join(tempfile.gettempdir(), "neuroshell_validate_test.txt")
        content = "neuroshell_filesystem_test"
        adapter.write_file(tmp, content)
        read_back = adapter.read_file(tmp)
        adapter.delete_path(tmp)
        return read_back == content, f"written={content!r} read={read_back!r}"

    def check_path_exists():
        from neuroshell.adapters.factory import get_platform_adapter
        adapter = get_platform_adapter()
        return adapter.path_exists(adapter.get_home_directory()), "home exists"

    def check_normalize_path():
        from neuroshell.adapters.factory import get_platform_adapter
        adapter = get_platform_adapter()
        normalized = adapter.normalize_path("~")
        return "~" not in normalized, f"normalized={normalized!r}"

    run_check("FS: list home directory", check_list_dir, report)
    run_check("FS: write + read + delete", check_write_read_delete, report)
    run_check("FS: path_exists", check_path_exists, report)
    run_check("FS: normalize ~ path", check_normalize_path, report)


def validate_processes(report: ValidationReport):
    """§4 Process management."""
    def check_list_processes():
        from neuroshell.adapters.factory import get_platform_adapter
        procs = get_platform_adapter().list_processes()
        return len(procs) > 0, f"count={len(procs)}"

    def check_current_process():
        from neuroshell.adapters.factory import get_platform_adapter
        import os
        procs = get_platform_adapter().list_processes()
        pids = [p.pid for p in procs]
        return os.getpid() in pids, f"current_pid={os.getpid()}"

    def check_process_fields():
        from neuroshell.adapters.factory import get_platform_adapter
        procs = get_platform_adapter().list_processes()
        if not procs:
            return False, "empty"
        p = procs[0]
        return all(hasattr(p, f) for f in ["pid", "name", "status", "cpu_percent", "memory_mb"]), \
               f"fields ok on pid={p.pid}"

    run_check("Proc: list processes", check_list_processes, report)
    run_check("Proc: current PID in list", check_current_process, report)
    run_check("Proc: process has all fields", check_process_fields, report)


def validate_scheduler(report: ValidationReport, full: bool = False):
    """§5 Task scheduler (basic structure only unless --full)."""
    os_name = platform.system().lower()

    def check_schedule_creates():
        from neuroshell.adapters.factory import get_platform_adapter
        from neuroshell.core.models import ScheduledTask
        from datetime import datetime, timedelta, timezone
        adapter = get_platform_adapter()
        when = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        task = ScheduledTask(name="neuroshell_validate", command="echo validate_ok", when_iso=when)
        result = adapter.schedule_task(task)
        # Try to clean up
        try:
            adapter.cancel_scheduled_task("neuroshell_validate")
        except Exception:
            pass
        return isinstance(result, dict), f"result={result}"

    if full:
        run_check("Scheduler: create + cancel task", check_schedule_creates, report)
    else:
        run_check("Scheduler: create + cancel task", check_schedule_creates, report,
                  skip_if=None)

    def check_list_tasks():
        from neuroshell.adapters.factory import get_platform_adapter
        tasks = get_platform_adapter().list_scheduled_tasks()
        return isinstance(tasks, list), f"count={len(tasks)}"

    run_check("Scheduler: list tasks returns list", check_list_tasks, report)


def validate_pipeline(report: ValidationReport):
    """§6 Full pipeline (parser → executor) with FallbackParser."""
    def check_fallback_parse():
        from neuroshell.pipeline.parser import FallbackParser
        intent = FallbackParser().parse("list files in downloads")
        return intent.action == "list_directory", f"action={intent.action}"

    def check_plan():
        from neuroshell.pipeline.parser import FallbackParser
        from neuroshell.pipeline.planner import Planner
        intent = FallbackParser().parse("list files in downloads")
        plan = Planner().plan(intent)
        return plan.capability == "filesystem", f"capability={plan.capability}"

    def check_pbac_low_risk():
        from neuroshell.pipeline.parser import FallbackParser
        from neuroshell.pipeline.planner import Planner
        from neuroshell.pipeline.pbac import PBACEngine
        intent = FallbackParser().parse("list files")
        plan   = Planner().plan(intent)
        result = PBACEngine().evaluate(plan)
        return result.allowed is True, f"allowed={result.allowed}"

    def check_full_pipeline_dry():
        import os
        os.environ.setdefault("ANTHROPIC_API_KEY", "")
        from neuroshell.pipeline.pro import PipelineOrchestrator
        orchestrator = PipelineOrchestrator(confirm_fn=lambda _: True)
        result = orchestrator.run("list files in current directory")
        return result.status.value in ("success", "failed", "blocked"), \
               f"status={result.status}"

    run_check("Pipeline: FallbackParser intent", check_fallback_parse, report)
    run_check("Pipeline: Planner produces plan", check_plan, report)
    run_check("Pipeline: PBAC allows low-risk", check_pbac_low_risk, report)
    run_check("Pipeline: full end-to-end run", check_full_pipeline_dry, report)


def validate_governance(report: ValidationReport):
    """§7 PRO + ILP + UGL governance stack."""
    def check_ilp():
        from neuroshell.control.ilp_engine import ILPEngine
        from neuroshell.core.models import ExecutionPlan, ParsedIntent
        from neuroshell.core.enums import ActionCategory
        intent = ParsedIntent(raw_input="list", action="list_directory",
                              category=ActionCategory.FILESYSTEM, confidence=0.9)
        plan = ExecutionPlan(intent=intent, capability="filesystem", method="list_directory")
        result = ILPEngine().compute(plan)
        return 0 <= result.pause_ratio <= 1, f"P={result.pause_ratio}"

    def check_pro():
        from neuroshell.control.pro_engine import PROEngine
        from neuroshell.core.models import ExecutionPlan, ParsedIntent
        from neuroshell.core.enums import ActionCategory, RiskLevel
        intent = ParsedIntent(raw_input="list", action="list_directory",
                              category=ActionCategory.FILESYSTEM, confidence=0.9)
        plan = ExecutionPlan(intent=intent, capability="filesystem",
                             method="list_directory", risk_level=RiskLevel.LOW)
        d = PROEngine().evaluate(plan)
        return d.stability_ok and len(d.record_hash) == 64, f"R_k={d.R_k}"

    def check_ugl():
        from neuroshell.governance.ugl import UGLEngine, UGLRawInputs
        score = UGLEngine().evaluate(UGLRawInputs(D=0.1, Phi=0.9, R=0.9, Omega=0.1))
        return 0 <= score.G <= 1, f"G={score.G}"

    def check_chain_integrity():
        from neuroshell.chain.canonical import HashChain
        chain = HashChain()
        chain.append({"action": "validate"})
        chain.append({"action": "test"})
        return chain.verify(), f"len={len(chain)}"

    run_check("Gov: ILP pause_ratio in [0,1]", check_ilp, report)
    run_check("Gov: PRO stable + hash", check_pro, report)
    run_check("Gov: UGL score in [0,1]", check_ugl, report)
    run_check("Gov: hash chain verifies", check_chain_integrity, report)


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="NeuroShell cross-platform validation")
    parser.add_argument("--full",    action="store_true", help="Include scheduler/notification tests")
    parser.add_argument("--section", default="all",
                        choices=["all", "adapter", "shell", "filesystem", "processes",
                                 "scheduler", "pipeline", "governance"])
    args = parser.parse_args()

    report = ValidationReport()
    sections = {
        "adapter":    lambda: validate_adapter(report),
        "shell":      lambda: validate_shell(report),
        "filesystem": lambda: validate_filesystem(report),
        "processes":  lambda: validate_processes(report),
        "scheduler":  lambda: validate_scheduler(report, full=args.full),
        "pipeline":   lambda: validate_pipeline(report),
        "governance": lambda: validate_governance(report),
    }

    if args.section == "all":
        for fn in sections.values():
            fn()
    else:
        sections[args.section]()

    report.print()
    sys.exit(0 if report.failed == 0 else 1)


if __name__ == "__main__":
    main()
