"""Tests for execution transparency progress tracker."""
from __future__ import annotations
import pytest
from neuroshell.utils.progress import PipelineProgress, execution_trace


class TestPipelineProgress:
    def test_start_adds_stage(self):
        p = PipelineProgress(verbose=False)
        p.start("parse", "Parsing…")
        assert len(p._stages) == 1
        assert p._stages[0]["status"] == "running"

    def test_done_updates_stage(self):
        p = PipelineProgress(verbose=False)
        p.start("parse", "Parsing…")
        p.done("parse", "list_directory (94%)")
        assert p._stages[0]["status"] == "ok"
        assert "list_directory" in p._stages[0]["detail"]

    def test_blocked_sets_blocked_status(self):
        p = PipelineProgress(verbose=False)
        p.start("pbac", "Checking permissions…")
        p.blocked("pbac", "missing: shell:dangerous")
        assert p._stages[0]["status"] == "blocked"

    def test_fail_sets_failed_status(self):
        p = PipelineProgress(verbose=False)
        p.start("execute", "Executing…")
        p.fail("execute", "OS error")
        assert p._stages[0]["status"] == "failed"

    def test_skip_sets_skipped_status(self):
        p = PipelineProgress(verbose=False)
        p.start("confirm", "Awaiting confirmation…")
        p.skip("confirm", "not required")
        assert p._stages[0]["status"] == "skipped"

    def test_multiple_stages(self):
        p = PipelineProgress(verbose=False)
        for stage in ["parse", "plan", "pbac", "execute"]:
            p.start(stage, f"{stage}…")
            p.done(stage, "ok")
        assert len(p._stages) == 4
        assert all(s["status"] == "ok" for s in p._stages)

    def test_context_manager_no_verbose(self):
        """Non-verbose mode must not raise."""
        with PipelineProgress(verbose=False) as p:
            p.start("parse", "Parsing…")
            p.done("parse", "done")

    def test_execution_trace_context_manager(self):
        with execution_trace("list files", verbose=False) as prog:
            prog.start("parse", "Parsing…")
            prog.done("parse", "list_directory")
            prog.start("execute", "Running…")
            prog.done("execute", "success")
        assert len(prog._stages) == 2

    def test_print_summary_non_verbose_does_not_raise(self):
        p = PipelineProgress(verbose=False)
        p.print_summary("success", 0.12)   # should be a no-op

    def test_stage_icons_cover_all_statuses(self):
        from neuroshell.utils.progress import STAGE_ICONS
        for status in ["pending", "running", "ok", "warn", "blocked", "failed", "skipped"]:
            assert status in STAGE_ICONS
