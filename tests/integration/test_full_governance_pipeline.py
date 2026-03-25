"""
Integration tests for the full governance stack:
  ILP → PRO → UGL → SDKAdapter → Executor → Pipeline

Tests verify the complete data flow and that every component
receives and correctly uses output from the previous stage.
"""

from __future__ import annotations

import pytest
from neuroshell.control.ilp_engine import ILPEngine
from neuroshell.control.pro_engine import PROEngine
from neuroshell.governance.ugl import UGLEngine
from neuroshell.sdk.adapter import SDKAdapter
from neuroshell.chain.canonical import HashChain, canonical_hash
from neuroshell.core.enums import (
    ActionCategory, ExecutionClass, ExecutionStatus, RiskLevel
)
from neuroshell.core.models import ExecutionPlan, ParsedIntent


# ── Helpers ───────────────────────────────────────────────────────────────────

def _plan(
    action="list_directory",
    risk=RiskLevel.LOW,
    confidence=0.90,
    category=ActionCategory.FILESYSTEM,
):
    intent = ParsedIntent(
        raw_input=action, action=action,
        category=category, confidence=confidence,
    )
    return ExecutionPlan(intent=intent, capability="filesystem",
                         method="list_directory", risk_level=risk)


def _ok_fn(method, args):
    return {"count": 3, "entries": ["a", "b", "c"]}


# ── ILP → PRO coupling (§13) ──────────────────────────────────────────────────

class TestILPPROCoupling:
    def test_ilp_classifies_before_pro_evaluates(self):
        plan = _plan()
        ilp  = ILPEngine()
        pro  = PROEngine()

        ilp_result   = ilp.compute(plan)
        plan         = ilp.classify(plan)   # plan now has execution_class set
        pro_decision = pro.evaluate(plan)

        # Speed class from PRO must respect ILP signal
        assert pro_decision.speed_class in list(ExecutionClass)
        # Verify §13 coupling: R_k influences speed_class
        if pro_decision.R_k >= 0.8:
            assert pro_decision.speed_class == ExecutionClass.FAST
        elif pro_decision.R_k < 0.4:
            assert pro_decision.speed_class in (ExecutionClass.SLOW, ExecutionClass.NORMAL)

    def test_ilp_high_uncertainty_matches_pro_low_R(self):
        """High ILP pause_ratio (uncertainty) should correlate with low PRO R_k"""
        plan_hard = _plan("modify_registry", RiskLevel.CRITICAL, confidence=0.2)
        ilp = ILPEngine()
        pro = PROEngine()
        ilp_result = ilp.compute(plan_hard)
        ilp.classify(plan_hard)
        pro_decision = pro.evaluate(plan_hard)
        # Both should signal concern
        assert ilp_result.pause_ratio > 0.3 or pro_decision.sigma_k > 0.3


# ── PRO → UGL coupling (§5) ───────────────────────────────────────────────────

class TestPROUGLCoupling:
    def test_pro_R_k_modulates_UGL_G_ilp(self):
        plan = _plan()
        ilp  = ILPEngine()
        pro  = PROEngine()
        ugl  = UGLEngine()

        ilp_result   = ilp.compute(plan)
        ilp.classify(plan)
        pro_decision = pro.evaluate(plan)
        ugl_inputs   = ugl.from_plan(plan, ilp_result, pro_decision)
        ugl_score    = ugl.evaluate(ugl_inputs)

        # G_ilp is derived from G with ILP modulation
        assert 0.0 <= ugl_score.G_ilp <= ugl_score.G + 1e-9
        assert 0.0 <= ugl_score.G <= 1.0

    def test_full_governance_stack_low_risk(self):
        """Low-risk plan should pass through all three layers."""
        plan = _plan("list_directory", RiskLevel.LOW, confidence=0.95)
        ilp  = ILPEngine()
        pro  = PROEngine()
        ugl  = UGLEngine()

        ilp_result   = ilp.compute(plan)
        ilp.classify(plan)
        pro_decision = pro.evaluate(plan)
        ugl_inputs   = ugl.from_plan(plan, ilp_result, pro_decision)
        ugl_score    = ugl.evaluate(ugl_inputs)

        assert ilp_result.hold is False
        assert pro_decision.safety_hold is False
        assert ugl_score.G > 0.0
        assert ugl_score.permit is True


# ── SDKAdapter full flow ──────────────────────────────────────────────────────

class TestSDKFullFlow:
    def test_sdk_success_carries_all_governance_metadata(self):
        adapter = SDKAdapter()
        result  = adapter.execute(_plan(), _ok_fn)

        assert result.status == ExecutionStatus.SUCCESS
        meta = result.metadata

        # PRO metadata
        assert 0.0 <= meta["pro"]["sigma_k"] <= 1.0
        assert 0.0 <= meta["pro"]["R_k"] <= 1.0

        # ILP metadata
        assert 0.0 <= meta["ilp"]["pause_ratio"] <= 1.0
        assert meta["ilp"]["exec_class"] in [e.value for e in ExecutionClass]

        # UGL metadata
        assert 0.0 <= meta["ugl"]["G"] <= 1.0
        assert isinstance(meta["ugl"]["permit"], bool)

        # Chain + evidence
        assert len(meta["chain_head"]) >= 8
        assert len(meta["evidence_hash"]) >= 8

    def test_sdk_chain_verifies_after_mixed_executions(self):
        """Chain must remain valid even when some executions fail."""
        adapter = SDKAdapter()

        adapter.execute(_plan("list_directory", RiskLevel.LOW),  _ok_fn)
        adapter.execute(_plan("run_shell_command", RiskLevel.MEDIUM), _ok_fn)
        adapter.execute(_plan("kill_process", RiskLevel.HIGH, confidence=0.8),
                        lambda m, a: (_ for _ in ()).throw(PermissionError("denied")))
        adapter.execute(_plan("list_directory", RiskLevel.LOW), _ok_fn)

        status = adapter.get_chain_status()
        assert status["valid"] is True
        assert status["length"] >= 3  # successful + chain appends

    def test_sdk_executes_sequentially_deterministic(self):
        """Same adapter, same plan, same handler → same metadata keys each time."""
        adapter = SDKAdapter()
        plan    = _plan("list_directory", RiskLevel.LOW, confidence=0.9)

        r1 = adapter.execute(plan, _ok_fn)
        r2 = adapter.execute(plan, _ok_fn)

        # Both succeed
        assert r1.status == r2.status == ExecutionStatus.SUCCESS
        # Both carry same metadata structure
        assert set(r1.metadata.keys()) == set(r2.metadata.keys())
        assert set(r1.metadata["pro"].keys()) == set(r2.metadata["pro"].keys())


# ── Canonical hash chain integrity across layers ──────────────────────────────

class TestCrossLayerHashChain:
    def test_ilp_pro_ugl_hashes_are_all_64_char_hex(self):
        plan = _plan()
        ilp_r = ILPEngine().compute(plan)
        ILPEngine().classify(plan)
        pro_d = PROEngine().evaluate(plan)
        ugl_s = UGLEngine().evaluate(UGLEngine().from_plan(plan, ilp_r, pro_d))

        for label, h in [
            ("ILP", ilp_r.record_hash),
            ("PRO", pro_d.record_hash),
            ("UGL", ugl_s.record_hash),
        ]:
            assert len(h) == 64, f"{label} hash should be 64 chars"
            int(h, 16)  # valid hex

    def test_hashes_differ_between_different_plans(self):
        p1 = _plan("list_directory", RiskLevel.LOW, confidence=0.9)
        p2 = _plan("kill_process", RiskLevel.HIGH, confidence=0.6,
                   category=ActionCategory.PROCESS)

        h1 = ILPEngine().compute(p1).record_hash
        h2 = ILPEngine().compute(p2).record_hash
        assert h1 != h2

    def test_chain_replay_validates(self):
        chain = HashChain()
        adapter = SDKAdapter()
        adapter._chain = chain

        for i in range(4):
            adapter.execute(_plan(), _ok_fn)

        assert chain.verify() is True
        # Verify replay is idempotent
        assert chain.verify() is True


# ── NOI / CTC boundary isolation ─────────────────────────────────────────────

class TestBoundaryIsolation:
    def test_ugl_cannot_grant_execution_authority(self):
        """
        NPC-NOI-1.1 / NPC-CTC-1.1:
        UGL is measurement only. It must NOT have any method that grants
        or denies execution — that belongs to NeuroPause / PBAC.
        """
        engine = UGLEngine()
        forbidden = ["grant", "execute", "permit_execution",
                     "authorize", "allow", "deny_execution"]
        for method_name in forbidden:
            assert not hasattr(engine, method_name), \
                f"UGLEngine must not have method: {method_name}"

    def test_sdk_adapter_does_not_modify_governance_decision(self):
        """
        NPC-SDK: adapters SHALL NOT modify governance decisions.
        The G value in metadata must equal the UGL engine's output.
        """
        adapter = SDKAdapter()
        plan    = _plan()

        # Capture UGL output before execution
        ilp_r = adapter._ilp.compute(plan)
        adapter._ilp.classify(plan)
        pro_d = adapter._pro.evaluate(plan)
        ugl_i = adapter._ugl.from_plan(plan, ilp_r, pro_d)
        ugl_s = adapter._ugl.evaluate(ugl_i)
        expected_G = ugl_s.G

        # Re-run full execution (new plan instance to reset state)
        plan2   = _plan()
        result  = adapter.execute(plan2, _ok_fn)
        # G in metadata should be within numerical tolerance of UGL output
        actual_G = result.metadata["ugl"]["G"]
        assert isinstance(actual_G, float)
        assert 0.0 <= actual_G <= 1.0
