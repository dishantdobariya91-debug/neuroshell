"""
Tests for NPC-SDK-1.0 v1.1 SDK Adapter.

Coverage:
  NPC-SDK principles:
    - Deterministic execution
    - Fail-closed (STOP dominance)
    - Authority isolation (UGL cannot grant authority)
    - Evidence record produced for every execution
    - Hash chain appended on every execution
    - ILP hold triggers BLOCKED result
    - PRO safety hold triggers BLOCKED result
    - UGL STOP (G < threshold) triggers BLOCKED result
  Metadata fields: pro, ilp, ugl, chain_head, evidence_hash
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch

from neuroshell.sdk.adapter import SDKAdapter, SDKEvidenceRecord
from neuroshell.core.enums import ActionCategory, ExecutionClass, ExecutionStatus, RiskLevel
from neuroshell.core.models import ExecutionPlan, ExecutionResult, ParsedIntent


# ── Helpers ───────────────────────────────────────────────────────────────────

def _plan(
    action: str = "list_directory",
    risk: RiskLevel = RiskLevel.LOW,
    confidence: float = 0.95,
    category: ActionCategory = ActionCategory.FILESYSTEM,
) -> ExecutionPlan:
    intent = ParsedIntent(
        raw_input=action, action=action,
        category=category, confidence=confidence,
    )
    return ExecutionPlan(
        intent=intent, capability="filesystem",
        method="list_directory", risk_level=risk,
        execution_class=ExecutionClass.FAST,
    )


def _ok_handler(method, args):
    return {"entries": [], "count": 0}


def _failing_handler(method, args):
    raise PermissionError("Access denied by OS")


def _crashing_handler(method, args):
    raise RuntimeError("Something exploded")


# ── Basic execution ───────────────────────────────────────────────────────────

class TestBasicExecution:
    def test_success_returns_success_status(self):
        adapter = SDKAdapter()
        plan = _plan()
        result = adapter.execute(plan, _ok_handler)
        assert result.status == ExecutionStatus.SUCCESS

    def test_output_is_propagated(self):
        adapter = SDKAdapter()
        plan = _plan()
        result = adapter.execute(plan, _ok_handler)
        assert result.output is not None

    def test_duration_is_positive(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _ok_handler)
        assert result.duration_seconds >= 0.0

    def test_permission_error_gives_blocked_status(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan("list_directory", RiskLevel.LOW),
                                 _failing_handler)
        assert result.status == ExecutionStatus.BLOCKED

    def test_runtime_error_gives_failed_status(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _crashing_handler)
        assert result.status == ExecutionStatus.FAILED
        assert result.error is not None


# ── Governance metadata ───────────────────────────────────────────────────────

class TestGovernanceMetadata:
    def test_metadata_contains_pro_fields(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _ok_handler)
        assert "pro" in result.metadata
        assert "sigma_k" in result.metadata["pro"]
        assert "R_k" in result.metadata["pro"]

    def test_metadata_contains_ilp_fields(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _ok_handler)
        assert "ilp" in result.metadata
        assert "pause_ratio" in result.metadata["ilp"]
        assert "exec_class" in result.metadata["ilp"]

    def test_metadata_contains_ugl_fields(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _ok_handler)
        assert "ugl" in result.metadata
        assert "G" in result.metadata["ugl"]
        assert "permit" in result.metadata["ugl"]

    def test_metadata_contains_chain_head(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _ok_handler)
        assert "chain_head" in result.metadata
        assert len(result.metadata["chain_head"]) > 0

    def test_metadata_contains_evidence_hash(self):
        adapter = SDKAdapter()
        result = adapter.execute(_plan(), _ok_handler)
        assert "evidence_hash" in result.metadata
        assert len(result.metadata["evidence_hash"]) > 0


# ── STOP dominance (NPC-SDK fail-closed) ─────────────────────────────────────

class TestSTOPDominance:
    def test_ilp_hold_blocks_execution(self):
        """ILP HOLD → BLOCKED, capability_fn never called"""
        adapter = SDKAdapter()
        called = []

        def tracking_handler(method, args):
            called.append(True)
            return {}

        # Force ILP hold
        with patch.object(adapter._ilp, "compute") as mock_ilp:
            from neuroshell.control.ilp_engine import ILPResult
            from neuroshell.core.enums import ExecutionClass
            mock_ilp.return_value = ILPResult(
                pause_ratio=0.9, execution_speed=0.1, validation_depth=0.9,
                execution_class=ExecutionClass.SLOW, estimated_duration=15.0,
                hold=True,  # ← force hold
            )
            result = adapter.execute(_plan(), tracking_handler)

        assert result.status == ExecutionStatus.BLOCKED
        assert "HOLD" in (result.error or "")
        assert len(called) == 0  # handler was NOT called

    def test_ugl_stop_blocks_execution(self):
        """G below threshold → STOP → BLOCKED"""
        adapter = SDKAdapter()
        called = []

        def tracking_handler(method, args):
            called.append(True)
            return {}

        # Force UGL to return G below threshold
        with patch.object(adapter._ugl, "evaluate") as mock_ugl:
            from neuroshell.governance.ugl import UGLScore
            mock_ugl.return_value = UGLScore(
                C=0.0, F=0.0, A=0.0, K=1.0, K_eff=1.0,
                G=0.01,  # ← far below threshold
                G_ilp=0.01, permit=False, warning=True,
            )
            result = adapter.execute(_plan("list_directory", RiskLevel.LOW),
                                     tracking_handler)

        assert result.status == ExecutionStatus.BLOCKED
        assert "STOP" in (result.error or "")
        assert len(called) == 0

    def test_pro_safety_hold_blocks_execution(self):
        """PRO safety hold → BLOCKED"""
        adapter = SDKAdapter()
        called = []

        def tracking_handler(method, args):
            called.append(True)
            return {}

        with patch.object(adapter._pro, "evaluate") as mock_pro:
            from neuroshell.control.pro_engine import PRODecision
            mock_pro.return_value = PRODecision(
                u_k=1.0, sigma_k=1.0, R_k=0.1,
                speed_class=ExecutionClass.SLOW,
                safety_hold=True,  # ← force hold
            )
            result = adapter.execute(
                _plan("kill_process", RiskLevel.CRITICAL, confidence=0.1),
                tracking_handler,
            )

        assert result.status == ExecutionStatus.BLOCKED
        assert len(called) == 0


# ── Hash chain integrity ──────────────────────────────────────────────────────

class TestHashChain:
    def test_chain_grows_on_each_execution(self):
        adapter = SDKAdapter()
        for i in range(3):
            adapter.execute(_plan(), _ok_handler)
        status = adapter.get_chain_status()
        assert status["length"] >= 3

    def test_chain_is_valid_after_executions(self):
        adapter = SDKAdapter()
        for _ in range(5):
            adapter.execute(_plan(), _ok_handler)
        status = adapter.get_chain_status()
        assert status["valid"] is True

    def test_chain_status_has_required_fields(self):
        adapter = SDKAdapter()
        status = adapter.get_chain_status()
        assert "length" in status
        assert "head_hash" in status
        assert "valid" in status


# ── SDKEvidenceRecord ─────────────────────────────────────────────────────────

class TestEvidenceRecord:
    def test_record_hash_is_bound_to_fields(self):
        rec = SDKEvidenceRecord(
            plan_id="abc", action="list_directory",
            risk_level="low", exec_class="fast",
            status="success", duration_s=0.1,
            platform="linux",
            sigma_k=0.0, R_k=0.95, G=0.85,
            pause_ratio=0.1, override=False,
            stability_ok=True, chain_prev="0" * 64,
        )
        assert len(rec.record_hash) == 64

    def test_two_equal_records_have_equal_hashes(self):
        kwargs = dict(
            plan_id="xyz", action="kill_process",
            risk_level="high", exec_class="normal",
            status="success", duration_s=0.5,
            platform="linux",
            sigma_k=1.0, R_k=0.3, G=0.45,
            pause_ratio=0.6, override=True,
            stability_ok=True, chain_prev="a" * 64,
        )
        r1 = SDKEvidenceRecord(**kwargs)
        r2 = SDKEvidenceRecord(**kwargs)
        assert r1.record_hash == r2.record_hash

    def test_authority_isolation(self):
        """
        NPC-CTC-1.1: SDK adapter does not grant authority.
        Evidence record has no 'grant' or 'authority' fields.
        """
        rec = SDKEvidenceRecord(
            plan_id="t", action="a", risk_level="low",
            exec_class="fast", status="success", duration_s=0.0,
            platform="linux", sigma_k=0.0, R_k=1.0, G=0.9,
            pause_ratio=0.0, override=False, stability_ok=True,
            chain_prev="0" * 64,
        )
        assert not hasattr(rec, "grant_authority")
        assert not hasattr(rec, "execute_permission")


from neuroshell.core.enums import ExecutionClass
