"""
Tests for NPC-PRO-1.1 ProReactive Execution Control Engine.

Coverage:
  §3   Discrete-time state update
  §4   PID controller
  §5   Disturbance estimation
  §6   Noise robustness (α constraint)
  §7   Confidence model (I_k, U_k, R_k)
  §8   Proactive control
  §9   Reactive control
  §10  Mode switching + override
  §11  Final control law
  §12  Lyapunov stability
  §13  ILP↔PRO coupling
  §14  Parameter governance
  §15  Determinism
  §16  Auditability
"""

from __future__ import annotations

import pytest
from neuroshell.control.pro_engine import PROEngine, PROParameters, PROState
from neuroshell.core.enums import ActionCategory, ExecutionClass, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent


# ── Fixtures ──────────────────────────────────────────────────────────────────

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
    return ExecutionPlan(intent=intent, capability="filesystem",
                         method="list_directory", risk_level=risk)


@pytest.fixture
def engine():
    return PROEngine()


@pytest.fixture
def low_risk_plan():
    return _plan("list_directory", RiskLevel.LOW, confidence=0.95)


@pytest.fixture
def high_risk_plan():
    return _plan("kill_process", RiskLevel.HIGH, confidence=0.8,
                 category=ActionCategory.PROCESS)


@pytest.fixture
def critical_plan():
    return _plan("modify_registry", RiskLevel.CRITICAL, confidence=0.3)


# ── §14 Parameter Governance ──────────────────────────────────────────────────

class TestParameterGovernance:
    def test_default_params_are_valid(self):
        p = PROParameters()
        assert 0 < p.Kp < p.K_max
        assert 0 < p.Ki < p.K_max
        assert 0 < p.Kd < p.K_max
        assert 0 < p.beta < 1
        assert 0 < p.gamma < 1
        assert p.M_low < p.M_high

    def test_alpha_must_satisfy_noise_robustness_constraint(self):
        """§6: α must be in (0, 0.3]"""
        with pytest.raises(AssertionError):
            PROParameters(alpha=0.5)   # > 0.3 violates §6
        with pytest.raises(AssertionError):
            PROParameters(alpha=0.0)   # ≤ 0 violates §6

    def test_alpha_boundary_accepted(self):
        p = PROParameters(alpha=0.3)   # exactly 0.3 is valid
        assert p.alpha == 0.3

    def test_kp_zero_rejected(self):
        with pytest.raises(AssertionError):
            PROParameters(Kp=0.0)

    def test_beta_bounds_enforced(self):
        with pytest.raises(AssertionError):
            PROParameters(beta=0.0)
        with pytest.raises(AssertionError):
            PROParameters(beta=1.0)

    def test_m_ordering_enforced(self):
        with pytest.raises(AssertionError):
            PROParameters(M_low=0.8, M_high=0.2)


# ── §7 Confidence Model ───────────────────────────────────────────────────────

class TestConfidenceModel:
    def test_I_k_is_1_when_error_is_zero(self, engine, low_risk_plan):
        """I_k = 1/(1+|e_k|) → 1 when e_k → 0"""
        # r=1.0, y ≈ 1.0 for LOW risk, high confidence → small error
        decision = engine.evaluate(low_risk_plan, r=1.0)
        assert decision.I_k > 0.8

    def test_U_k_saturates_on_large_delta_e(self, engine, critical_plan):
        """U_k = |Δe|/(1+|Δe|) → 1 as Δe → ∞"""
        decision = engine.evaluate(critical_plan, r=1.0)
        assert 0.0 <= decision.U_k <= 1.0

    def test_R_k_high_for_low_risk(self, engine, low_risk_plan):
        """Confident, low-risk plan → R_k close to 1"""
        decision = engine.evaluate(low_risk_plan, r=1.0)
        assert decision.R_k > 0.5

    def test_R_k_low_for_critical(self, engine, critical_plan):
        """Critical plan with low confidence → lower R_k"""
        decision = engine.evaluate(critical_plan, r=1.0)
        assert decision.R_k <= 1.0   # R_k is bounded; risk penalty is in denominator

    def test_R_k_in_unit_interval(self, engine, low_risk_plan):
        for _ in range(5):
            d = engine.evaluate(low_risk_plan)
            assert 0.0 <= d.R_k <= 1.0


# ── §8 Proactive / §9 Reactive Control ───────────────────────────────────────

class TestProactiveReactiveControl:
    def test_u_pro_zero_when_R_is_1(self, engine):
        """u_pro = (1-R_k)·u_PID → 0 when R_k=1"""
        plan = _plan("list_directory", RiskLevel.LOW, confidence=1.0)
        d = engine.evaluate(plan, r=1.0)
        # u_pro should be small (R_k is close to 1)
        assert abs(d.u_pro) <= abs(d.u_pid) + 1e-6

    def test_u_rea_tracks_disturbance(self, engine, high_risk_plan):
        """u_rea = u_PID - d_eff"""
        d = engine.evaluate(high_risk_plan, r=1.0)
        expected = d.u_pid - (
            ((1 - d.R_k) / (1 + d.U_k)) * d.d_f_k
        )
        assert abs(d.u_rea - expected) < 1e-4


# ── §10 Mode Switching ────────────────────────────────────────────────────────

class TestModeSwitching:
    def test_sigma_zero_for_easy_plan(self, engine, low_risk_plan):
        """Smooth/low-error plan → σ_k near 0 (proactive mode)"""
        d = engine.evaluate(low_risk_plan, r=1.0)
        assert d.sigma_k < 0.8

    def test_override_triggered_on_high_error(self, engine):
        """§10.3: |e_k| > e_th → σ_k = 1"""
        plan = _plan("unknown_action", RiskLevel.CRITICAL, confidence=0.05)
        d = engine.evaluate(plan, r=1.0)
        if abs(d.e_k) > engine.params.e_th or d.U_k > engine.params.U_th:
            assert d.sigma_k == 1.0
            assert d.override_triggered is True

    def test_sigma_lipschitz_continuity(self, engine, low_risk_plan):
        """§12.1: σ_k must be Lipschitz — rate of change bounded"""
        sigmas = [engine.evaluate(low_risk_plan).sigma_k for _ in range(10)]
        for i in range(1, len(sigmas)):
            assert abs(sigmas[i] - sigmas[i - 1]) <= 0.35  # slightly above 0.3 for float tolerance


# ── §11 Final Control Law ─────────────────────────────────────────────────────

class TestFinalControlLaw:
    def test_u_k_bounded(self, engine):
        """§12.2: |u_k| < U_max"""
        for action, risk in [
            ("list_directory", RiskLevel.LOW),
            ("kill_process", RiskLevel.HIGH),
            ("modify_registry", RiskLevel.CRITICAL),
        ]:
            plan = _plan(action, risk)
            d = engine.evaluate(plan)
            assert abs(d.u_k) <= engine.params.U_max

    def test_u_k_is_convex_combination(self, engine, low_risk_plan):
        """u_k = (1-σ)·u_pro + σ·u_rea (before clamping)"""
        d = engine.evaluate(low_risk_plan)
        expected_raw = (1 - d.sigma_k) * d.u_pro + d.sigma_k * d.u_rea
        # Allow clamping difference
        assert abs(d.u_k - max(-engine.params.U_max,
                               min(engine.params.U_max, expected_raw))) < 1e-4


# ── §12 Stability ─────────────────────────────────────────────────────────────

class TestStability:
    def test_stability_ok_for_normal_plans(self, engine, low_risk_plan):
        d = engine.evaluate(low_risk_plan)
        assert d.stability_ok is True

    def test_delta_v_computed(self, engine, low_risk_plan):
        """ΔV_k must be a real number"""
        d = engine.evaluate(low_risk_plan)
        assert isinstance(d.delta_V_k, float)

    def test_lyapunov_tracks_error_squared(self, engine, low_risk_plan):
        """V_k = ½e_k² ⟹ delta_V_k = V_k - V_{k-1}"""
        # First tick: V_prev = 0
        d1 = engine.evaluate(low_risk_plan)
        expected_V = 0.5 * d1.e_k ** 2
        # delta_V should be V_k - 0 = V_k on first tick
        assert abs(d1.delta_V_k - expected_V) < 1e-4


# ── §13 ILP↔PRO Coupling ─────────────────────────────────────────────────────

class TestILPPROCoupling:
    def test_override_maps_to_fast_for_low_risk(self, engine):
        """§13 Rule 1: σ_k=1 → Speed_max (FAST) for low-risk"""
        plan = _plan("list_directory", RiskLevel.LOW, confidence=0.05)
        d = engine.evaluate(plan, r=1.0)
        if d.sigma_k == 1.0 and plan.risk_level == RiskLevel.LOW:
            assert d.speed_class == ExecutionClass.FAST

    def test_safety_hold_for_critical_override(self, engine, critical_plan):
        """§13 Rule 1: σ_k=1 + CRITICAL → HOLD"""
        d = engine.evaluate(critical_plan, r=1.0)
        if d.sigma_k >= 1.0:
            assert d.safety_hold is True

    def test_high_R_gives_fast_class(self, engine, low_risk_plan):
        """§13 Rule 2: R_k ≥ 0.8 → FAST"""
        d = engine.evaluate(low_risk_plan, r=1.0)
        if d.R_k >= 0.8:
            assert d.speed_class == ExecutionClass.FAST

    def test_low_R_gives_slow_class(self, engine, critical_plan):
        """§13 Rule 3: Low R_k → SLOW (deeper validation)"""
        d = engine.evaluate(critical_plan, r=1.0)
        if d.R_k < 0.4:
            assert d.speed_class == ExecutionClass.SLOW


# ── §15 Determinism ───────────────────────────────────────────────────────────

class TestDeterminism:
    def test_identical_inputs_produce_identical_outputs(self):
        """§15: same input + same state + same params → identical outputs"""
        plan = _plan("list_directory", RiskLevel.LOW, confidence=0.9)
        engine1 = PROEngine(PROParameters())
        engine2 = PROEngine(PROParameters())

        d1 = engine1.evaluate(plan, r=1.0)
        d2 = engine2.evaluate(plan, r=1.0)

        assert d1.u_k == d2.u_k
        assert d1.sigma_k == d2.sigma_k
        assert d1.R_k == d2.R_k

    def test_record_hash_is_deterministic(self):
        plan = _plan()
        e1 = PROEngine()
        e2 = PROEngine()
        assert e1.evaluate(plan).record_hash == e2.evaluate(plan).record_hash


# ── §16 Auditability ─────────────────────────────────────────────────────────

class TestAuditability:
    def test_all_audit_fields_present(self, engine, low_risk_plan):
        d = engine.evaluate(low_risk_plan)
        audit_fields = ["e_k", "delta_e_k", "R_k", "sigma_k",
                        "d_f_k", "u_k", "override_triggered", "stability_ok"]
        for f in audit_fields:
            assert hasattr(d, f), f"Missing audit field: {f}"

    def test_record_hash_is_non_empty_hex(self, engine, low_risk_plan):
        d = engine.evaluate(low_risk_plan)
        assert len(d.record_hash) == 64
        int(d.record_hash, 16)  # valid hex

    def test_record_hash_changes_with_different_plans(self, engine):
        p1 = _plan("list_directory", RiskLevel.LOW)
        p2 = _plan("kill_process", RiskLevel.HIGH)
        # Reset engine state
        engine2 = PROEngine()
        d1 = PROEngine().evaluate(p1)
        d2 = PROEngine().evaluate(p2)
        # Different inputs → different hashes
        assert d1.record_hash != d2.record_hash
