"""
Tests for UGL-1.0-SCHEMA-CTS v1.1 Unified Governance Logic.

Coverage:
  §4.2  Normalization: C, F, A, K all clamped to [0,1]
  §4.3  Chaos gating K_eff = λK + (1-λ)K²  /  K_eff = K
  §4.4  Governance score G = C·F·A·(1-K_eff)
  §5    ILP modulation (advisory only)
  NOI / CTC: UGL is measurement only, never grants authority
  Determinism invariants
  Canonical hash
"""

from __future__ import annotations

import pytest
from neuroshell.governance.ugl import (
    UGLConstants, UGLEngine, UGLNormalization, UGLRawInputs, UGLScore,
)


@pytest.fixture
def engine():
    return UGLEngine()


def _inputs(D=0.0, Phi=1.0, R=1.0, Omega=0.0, ilp_P=0.0, ilp_Rk=1.0):
    return UGLRawInputs(D=D, Phi=Phi, R=R, Omega=Omega,
                        ilp_pause_ratio=ilp_P, ilp_R_k=ilp_Rk)


# ── §4.4 Governance score range ───────────────────────────────────────────────

class TestGovernanceScore:
    def test_G_in_unit_interval(self, engine):
        for D in [0.0, 0.3, 0.8]:
            for Omega in [0.0, 0.5, 1.0]:
                score = engine.evaluate(_inputs(D=D, Omega=Omega))
                assert 0.0 <= score.G <= 1.0, \
                    f"G={score.G} out of [0,1] for D={D}, Omega={Omega}"

    def test_perfect_conditions_G_near_one(self, engine):
        """D=0, Phi=1, R=1, Omega=0 → G close to 1"""
        score = engine.evaluate(_inputs(D=0.0, Phi=1.0, R=1.0, Omega=0.0))
        assert score.G > 0.7

    def test_worst_conditions_G_near_zero(self, engine):
        """D=1, Phi=0, R=0, Omega=1 → G near 0"""
        score = engine.evaluate(_inputs(D=1.0, Phi=0.0, R=0.0, Omega=1.0))
        assert score.G < 0.1

    def test_high_pressure_reduces_G(self, engine):
        """Increasing Omega reduces G monotonically"""
        scores = [
            engine.evaluate(_inputs(Omega=o)).G
            for o in [0.0, 0.3, 0.6, 0.9]
        ]
        for i in range(len(scores) - 1):
            assert scores[i] >= scores[i + 1], \
                f"G not monotonically decreasing: {scores}"


# ── §4.2 Normalisation ────────────────────────────────────────────────────────

class TestNormalisation:
    def test_C_F_A_K_in_unit_interval(self, engine):
        score = engine.evaluate(_inputs(D=0.5, Phi=0.7, R=0.8, Omega=0.4))
        for name, val in [("C", score.C), ("F", score.F),
                           ("A", score.A), ("K", score.K)]:
            assert 0.0 <= val <= 1.0, f"{name}={val} out of [0,1]"

    def test_input_exceeding_max_is_clamped(self):
        """Inputs above D_max/Phi_max etc. must be clamped to [0,1]"""
        norm = UGLNormalization(D_max=0.5)  # D > D_max after norm
        engine = UGLEngine(norm=norm)
        score = engine.evaluate(_inputs(D=2.0))   # 2.0 / 0.5 = 4 → clamp to 1
        assert score.C == 0.0                      # C = 1 - 1 = 0

    def test_coherence_formula(self, engine):
        """C = 1 - D/(D_max + δ_D)"""
        score = engine.evaluate(_inputs(D=0.5, Phi=1.0, R=1.0, Omega=0.0))
        expected_C = 1.0 - 0.5  # with default D_max=1, δ=0
        assert abs(score.C - expected_C) < 0.01


# ── §4.3 Chaos gating ─────────────────────────────────────────────────────────

class TestChaosGating:
    def test_chaos_on_K_eff_is_nonlinear(self):
        """K_eff = λK + (1-λ)K² with chaos gating ON"""
        consts = UGLConstants(use_chaos_gating=True, lambda_chaos=0.7)
        engine = UGLEngine(constants=consts)
        K_raw = 0.6
        score = engine.evaluate(_inputs(Omega=K_raw))
        expected_K_eff = 0.7 * K_raw + 0.3 * K_raw ** 2
        assert abs(score.K_eff - expected_K_eff) < 0.05  # allow normalisation difference

    def test_chaos_off_K_eff_equals_K(self):
        """K_eff = K with chaos gating OFF"""
        consts = UGLConstants(use_chaos_gating=False)
        engine = UGLEngine(constants=consts)
        score = engine.evaluate(_inputs(Omega=0.5))
        assert abs(score.K_eff - score.K) < 1e-6


# ── §5 ILP modulation ─────────────────────────────────────────────────────────

class TestILPModulation:
    def test_G_ilp_never_exceeds_G(self, engine):
        """ILP can only reduce G, never increase it"""
        for P in [0.0, 0.3, 0.7, 1.0]:
            score = engine.evaluate(_inputs(ilp_P=P))
            assert score.G_ilp <= score.G + 1e-9, \
                f"G_ilp={score.G_ilp} > G={score.G} for P={P}"

    def test_zero_ilp_pause_G_ilp_equals_G(self, engine):
        score = engine.evaluate(_inputs(ilp_P=0.0))
        assert abs(score.G_ilp - score.G) < 1e-9

    def test_high_ilp_pause_reduces_G_ilp(self, engine):
        s0 = engine.evaluate(_inputs(ilp_P=0.0))
        s1 = engine.evaluate(_inputs(ilp_P=0.9))
        assert s1.G_ilp <= s0.G_ilp

    def test_ilp_disabled_leaves_G_ilp_equal_G(self):
        consts = UGLConstants(ilp_enabled=False)
        engine = UGLEngine(constants=consts)
        score = engine.evaluate(_inputs(ilp_P=0.9))
        assert abs(score.G_ilp - score.G) < 1e-9


# ── Advisory thresholds ───────────────────────────────────────────────────────

class TestAdvisoryThresholds:
    def test_permit_true_for_healthy_state(self, engine):
        score = engine.evaluate(_inputs())
        assert score.permit is True

    def test_permit_false_below_threshold(self, engine):
        """G below PERMIT_THRESHOLD → advisory deny"""
        score = engine.evaluate(_inputs(D=1.0, Phi=0.0, R=0.0, Omega=1.0))
        assert score.permit is False

    def test_warning_true_when_G_below_warning_threshold(self, engine):
        score = engine.evaluate(_inputs(D=0.8, Omega=0.7))
        if score.G < engine.WARNING_THRESHOLD:
            assert score.warning is True

    def test_ugl_is_measurement_only(self, engine):
        """
        NPC-CTC-1.1: UGL SHALL NOT grant execution authority.
        UGLScore has no 'execute' field — it is advisory only.
        """
        score = engine.evaluate(_inputs())
        assert not hasattr(score, "execute")
        assert not hasattr(score, "grant_authority")
        assert not hasattr(score, "permit_execution")


# ── Determinism ───────────────────────────────────────────────────────────────

class TestDeterminism:
    def test_identical_inputs_give_identical_scores(self):
        inputs = _inputs(D=0.3, Phi=0.8, R=0.7, Omega=0.2, ilp_P=0.15)
        s1 = UGLEngine().evaluate(inputs)
        s2 = UGLEngine().evaluate(inputs)
        assert s1.G == s2.G
        assert s1.C == s2.C
        assert s1.record_hash == s2.record_hash

    def test_record_hash_is_64_char_hex(self, engine):
        score = engine.evaluate(_inputs())
        assert len(score.record_hash) == 64
        int(score.record_hash, 16)  # valid hex

    def test_different_inputs_different_hashes(self, engine):
        s1 = engine.evaluate(_inputs(D=0.1))
        s2 = engine.evaluate(_inputs(D=0.9))
        assert s1.record_hash != s2.record_hash


# ── from_plan integration ─────────────────────────────────────────────────────

class TestFromPlan:
    def test_from_plan_returns_valid_inputs(self):
        from neuroshell.core.models import ExecutionPlan, ParsedIntent
        intent = ParsedIntent(raw_input="list files", action="list_directory",
                              category="filesystem", confidence=0.9)
        from neuroshell.core.enums import ExecutionClass
        plan = ExecutionPlan(intent=intent, capability="filesystem",
                             method="list_directory", risk_level=RiskLevel.LOW,
                             execution_class=ExecutionClass.FAST,
                             estimated_duration_seconds=0.1)
        engine = UGLEngine()
        inputs = engine.from_plan(plan)
        assert 0.0 <= inputs.D <= 1.0
        assert 0.0 <= inputs.Phi <= 1.0
        assert 0.0 <= inputs.R <= 1.0
        assert 0.0 <= inputs.Omega <= 1.0

    def test_from_plan_critical_gives_high_Omega(self):
        from neuroshell.core.models import ExecutionPlan, ParsedIntent
        intent = ParsedIntent(raw_input="x", action="x",
                              category="system", confidence=0.5)
        plan = ExecutionPlan(intent=intent, capability="system",
                             method="x", risk_level=RiskLevel.CRITICAL)
        engine = UGLEngine()
        inputs = engine.from_plan(plan)
        assert inputs.Omega == 1.0


from neuroshell.core.enums import RiskLevel
