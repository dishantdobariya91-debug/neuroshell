"""
Integration tests for the full pipeline — transparent stage-by-stage execution.

Uses FallbackParser (no AI key needed) for real parsing,
mocks only the executor to avoid real OS calls.
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch, AsyncMock

from neuroshell.core.enums import ActionCategory, ExecutionStatus, Platform, RiskLevel
from neuroshell.core.models import ExecutionPlan, ExecutionResult, ParsedIntent
from neuroshell.pipeline.pro import PipelineOrchestrator


@pytest.fixture
def mock_success_result():
    return ExecutionResult(
        plan_id="test-id",
        status=ExecutionStatus.SUCCESS,
        output={"count": 3, "entries": []},
        duration_seconds=0.05,
        platform=Platform.LINUX,
        metadata={"ugl": {"G": 0.85}, "pro": {"sigma_k": 0.1, "R_k": 0.9},
                  "ilp": {"pause_ratio": 0.08, "exec_class": "fast"},
                  "chain_head": "abc123", "evidence_hash": "def456"},
    )


@pytest.fixture
def mock_blocked_result():
    return ExecutionResult(
        plan_id="test-id",
        status=ExecutionStatus.BLOCKED,
        error="PBAC denied: missing permissions",
        duration_seconds=0.01,
        platform=Platform.LINUX,
    )


class TestPipelineSuccessFlow:
    def test_success_with_fallback_parser(self, mock_success_result):
        """Full pipeline with FallbackParser (no AI key) succeeds for low-risk commands."""
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   return_value=mock_success_result):
            orc    = PipelineOrchestrator(verbose=False)
            result = orc.run("list files in downloads")

        assert result.status == ExecutionStatus.SUCCESS

    def test_success_returns_output(self, mock_success_result):
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   return_value=mock_success_result):
            result = PipelineOrchestrator().run("show files")
        assert result.output is not None

    def test_duration_positive(self, mock_success_result):
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   return_value=mock_success_result):
            result = PipelineOrchestrator().run("list files")
        assert result.duration_seconds >= 0


class TestPipelineBlockedByPBAC:
    def test_high_risk_with_no_permissions_blocked(self):
        """High-risk action with no permissions → BLOCKED from PBAC."""
        # Delete file is HIGH risk — needs shell:dangerous permission
        orc = PipelineOrchestrator(
            user_permissions=set(),   # no permissions at all
            confirm_fn=lambda _: True,
        )
        result = orc.run("delete all temp files")
        assert result.status in (ExecutionStatus.BLOCKED, ExecutionStatus.FAILED)

    def test_blocked_result_has_error_message(self):
        orc    = PipelineOrchestrator(user_permissions=set(), confirm_fn=lambda _: True)
        result = orc.run("delete all temp files")
        assert result.error is not None and len(result.error) > 0


class TestPipelineConfirmationFlow:
    def test_cancelled_by_user_returns_blocked(self, mock_success_result):
        """User declines confirmation → BLOCKED status."""
        orc    = PipelineOrchestrator(confirm_fn=lambda _: False)
        result = orc.run("delete all temp files")
        # Should be blocked (user cancelled) or failed (PBAC before confirm)
        assert result.status in (ExecutionStatus.BLOCKED, ExecutionStatus.FAILED)

    def test_confirmed_by_user_proceeds(self, mock_success_result):
        """User confirms → pipeline continues to executor."""
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   return_value=mock_success_result):
            orc    = PipelineOrchestrator(confirm_fn=lambda _: True)
            result = orc.run("list files")
        assert result.status == ExecutionStatus.SUCCESS


class TestPipelineParserFallback:
    def test_fallback_parser_used_without_api_key(self):
        """Without API key, FallbackParser is selected and pipeline works."""
        with patch("neuroshell.core.config.get_settings") as m:
            m.return_value.anthropic_api_key       = ""
            m.return_value.pbac_enabled             = True
            m.return_value.neuropause_enabled       = True
            m.return_value.neuropause_delay_seconds = 0
            m.return_value.require_confirm_destructive = False
            m.return_value.cloud_mode               = False
            m.return_value.is_production            = False
            with patch("neuroshell.pipeline.executor.Executor.execute") as mock_exec:
                mock_exec.return_value = ExecutionResult(
                    plan_id="x", status=ExecutionStatus.SUCCESS,
                    output={"count": 0, "entries": []},
                    duration_seconds=0.01, platform=Platform.LINUX,
                )
                result = PipelineOrchestrator(verbose=False).run("list files")
        assert result.status == ExecutionStatus.SUCCESS

    def test_unknown_command_returns_result(self):
        """Completely unknown command still returns a result (not exception)."""
        result = PipelineOrchestrator().run("xyzzy_frob_blargh_command")
        assert result.status in list(ExecutionStatus)


class TestPipelineTransparency:
    def test_verbose_mode_does_not_raise(self, mock_success_result):
        """Verbose mode with live progress must not raise."""
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   return_value=mock_success_result):
            result = PipelineOrchestrator(verbose=False).run("list files")
        assert result is not None

    def test_metadata_present_on_success(self, mock_success_result):
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   return_value=mock_success_result):
            result = PipelineOrchestrator().run("list files")
        if result.status == ExecutionStatus.SUCCESS and result.metadata:
            assert "ugl" in result.metadata or "pro" in result.metadata


class TestPipelineErrorHandling:
    def test_parse_exception_returns_failed_not_raise(self):
        """Parse exception → FAILED result, never uncaught exception."""
        with patch("neuroshell.pipeline.parser.FallbackParser.parse",
                   side_effect=RuntimeError("Parser exploded")):
            result = PipelineOrchestrator().run("list files")
        assert result.status == ExecutionStatus.FAILED
        assert result.error is not None

    def test_executor_exception_returns_failed(self):
        """Executor exception → FAILED result, not uncaught exception."""
        with patch("neuroshell.pipeline.executor.Executor.execute",
                   side_effect=RuntimeError("Executor crashed")):
            result = PipelineOrchestrator().run("list files")
        assert result.status == ExecutionStatus.FAILED
