"""
Tests for NPC-DCS-1.1 Intelligent Logic Pause (ILP) engine.

Coverage:
  §4  Pause ratio P = U/(I+U)
  §4  Speed ∝ (1-P), ValidationDepth ∝ P
  §4  High uncertainty → slow/deep; High confidence → fast deterministic
  §4  Critical instability → HOLD/BLOCK
  Determinism invariants
  ILPResult canonical hash
"""

from __future__ import annotations

import pytest
from neuroshell.control.ilp_engine import ILPEngine, ILPResult
from neuroshell.core.enums import ActionCategory, ExecutionClass, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent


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
    return ExecutionPlan(intent=intent, capability="test", method="test", risk_level=risk)


@pytest.fixture
def engine():
    return ILPEngine()


# ── §4 Pause ratio ────────────────────────────────────────────────────────────

class TestPauseRatio:
    def test_P_in_unit_interval(self, engine):
        for risk in RiskLevel:
            for conf in [0.1, 0.5, 0.9]:
                plan = _plan(risk=risk, confidence=conf)
                result = engine.compute(plan)
                assert 0.0 <= result.pause_ratio <= 1.0, \
                    f"P={result.pause_ratio} out of [0,1] for {risk}/{conf}"

    def test_speed_plus_depth_equals_one(self, engine):
        """execution_speed + validation_depth = 1.0  (they are 1-P and P)"""
        plan = _plan()
        result = engine.compute(plan)
        assert abs(result.execution_speed + result.validation_depth - 1.0) < 1e-9

    def test_high_confidence_low_risk_gives_low_P(self, engine):
        """High confidence + LOW risk → low pause ratio → fast execution"""
        plan = _plan("list_directory", RiskLevel.LOW, confidence=1.0)
        result = engine.compute(plan)
        assert result.pause_ratio < 0.4

    def test_low_confidence_critical_risk_gives_high_P(self, engine):
        """Low confidence + CRITICAL risk → high pause ratio → slow validation"""
        plan = _plan("modify_registry", RiskLevel.CRITICAL, confidence=0.1)
        result = engine.compute(plan)
        assert result.pause_ratio > 0.5

    def test_P_formula_satisfied(self, engine):
        """P = U/(I+U) must hold for all inputs"""
        plan = _plan("run_shell_command", RiskLevel.MEDIUM, confidence=0.7)
        result = engine.compute(plan)
        I, U = result.I_confidence, result.U_uncertainty
        expected_P = U / (I + U) if (I + U) > 0 else 0.5
        assert abs(result.pause_ratio - expected_P) < 1e-4  # 4dp rounding tolerance


# ── §4 Execution class ────────────────────────────────────────────────────────

class TestExecutionClass:
    def test_fast_read_is_fast_class(self, engine):
        plan = _plan("list_directory", RiskLevel.LOW, confidence=1.0)
        result = engine.compute(plan)
        assert result.execution_class == ExecutionClass.FAST

    def test_email_is_slow_class(self, engine):
        plan = _plan("send_email", RiskLevel.MEDIUM, confidence=0.9,
                     category=ActionCategory.MICROSOFT)
        result = engine.compute(plan)
        assert result.execution_class == ExecutionClass.SLOW

    def test_shell_command_is_normal(self, engine):
        plan = _plan("run_shell_command", RiskLevel.MEDIUM, confidence=0.8,
                     category=ActionCategory.SHELL)
        result = engine.compute(plan)
        assert result.execution_class == ExecutionClass.NORMAL

    def test_high_pause_ratio_forces_slow(self, engine):
        """P > 0.7 → SLOW regardless of estimated duration"""
        plan = _plan("unknown_action", RiskLevel.CRITICAL, confidence=0.05)
        result = engine.compute(plan)
        if result.pause_ratio > 0.7:
            assert result.execution_class == ExecutionClass.SLOW

    def test_classify_mutates_plan(self, engine):
        plan = _plan("list_directory", RiskLevel.LOW, confidence=0.95)
        updated = engine.classify(plan)
        assert updated.execution_class is not None
        assert updated.estimated_duration_seconds > 0


# ── §4 HOLD / BLOCK ───────────────────────────────────────────────────────────

class TestHoldBlock:
    def test_critical_low_confidence_triggers_hold(self, engine):
        """CRITICAL + confidence < 0.5 → hold=True"""
        plan = _plan("modify_system", RiskLevel.CRITICAL, confidence=0.3)
        result = engine.compute(plan)
        assert result.hold is True

    def test_critical_high_confidence_no_hold(self, engine):
        """CRITICAL + confidence ≥ 0.5 → hold=False"""
        plan = _plan("modify_system", RiskLevel.CRITICAL, confidence=0.9)
        result = engine.compute(plan)
        assert result.hold is False

    def test_low_risk_never_holds(self, engine):
        plan = _plan("list_directory", RiskLevel.LOW, confidence=0.1)
        result = engine.compute(plan)
        assert result.hold is False


# ── Determinism ───────────────────────────────────────────────────────────────

class TestDeterminism:
    def test_identical_plans_give_identical_results(self):
        plan = _plan("run_shell_command", RiskLevel.MEDIUM, confidence=0.75)
        e1 = ILPEngine()
        e2 = ILPEngine()
        r1 = e1.compute(plan)
        r2 = e2.compute(plan)
        assert r1.pause_ratio == r2.pause_ratio
        assert r1.execution_class == r2.execution_class
        assert r1.estimated_duration == r2.estimated_duration

    def test_hash_deterministic(self):
        plan = _plan()
        r1 = ILPEngine().compute(plan)
        r2 = ILPEngine().compute(plan)
        assert r1.record_hash == r2.record_hash

    def test_different_plans_give_different_hashes(self):
        p1 = _plan("list_directory", RiskLevel.LOW, confidence=0.9)
        p2 = _plan("kill_process", RiskLevel.HIGH, confidence=0.6)
        r1 = ILPEngine().compute(p1)
        r2 = ILPEngine().compute(p2)
        assert r1.record_hash != r2.record_hash


# ── ILPResult fields ──────────────────────────────────────────────────────────

class TestILPResultFields:
    def test_all_fields_present(self, engine):
        plan = _plan()
        r = engine.compute(plan)
        required = [
            "pause_ratio", "execution_speed", "validation_depth",
            "execution_class", "estimated_duration", "hold",
            "I_confidence", "U_uncertainty", "record_hash",
        ]
        for f in required:
            assert hasattr(r, f), f"Missing field: {f}"

    def test_confidence_and_uncertainty_in_range(self, engine):
        for risk in RiskLevel:
            plan = _plan(risk=risk)
            r = engine.compute(plan)
            assert 0.0 < r.I_confidence <= 1.0
            assert 0.0 < r.U_uncertainty <= 1.0

    def test_estimated_duration_positive(self, engine):
        plan = _plan()
        r = engine.compute(plan)
        assert r.estimated_duration > 0
