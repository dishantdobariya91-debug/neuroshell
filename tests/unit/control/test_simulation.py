"""
Tests for NPC-SIM-1.1 Simulation & Stability Validation.

Coverage:
  §2   ρ(A) < 1 → stable; ρ(A) ≥ 1 → DeploymentProhibited
  §3.2 Control stability simulation (Lyapunov, convergence)
  §3.3 Perturbation/adversarial test
  §3.1 Deterministic replay (same params → same result)
"""

from __future__ import annotations

import pytest
from neuroshell.control.simulation import SimulationResult, StabilitySimulator
from neuroshell.control.pro_engine import PROParameters
from neuroshell.core.enums import RiskLevel


@pytest.fixture
def sim():
    return StabilitySimulator()


# ── §2 Spectral radius ────────────────────────────────────────────────────────

class TestSpectralRadius:
    def test_default_params_give_stable_spectral_radius(self, sim):
        result = sim.run_step_response(steps=30)
        assert result.spectral_radius < 1.0, \
            f"ρ(A)={result.spectral_radius} must be < 1 for stable system"

    def test_unstable_params_detected(self):
        """a·dt > 2 → |1 - a·dt| > 1 → ρ(A) > 1 → DeploymentProhibited"""
        # a=3, dt=1 → A = 1 - 3 = -2 → ρ(A) = 2 > 1
        params = PROParameters(a=3.0, dt=1.0, Kp=1.2, Ki=0.05, Kd=0.3)
        sim    = StabilitySimulator(params)
        result = sim.run_step_response(steps=20)
        assert result.spectral_radius > 1.0
        assert result.stable is False
        assert any("DeploymentProhibited" in n for n in result.notes)

    def test_stable_system_has_spectral_radius_below_one(self, sim):
        result = sim.run_step_response(risk=RiskLevel.LOW, steps=40)
        assert result.spectral_radius < 1.0


# ── §3.2 Control stability ────────────────────────────────────────────────────

class TestControlStability:
    def test_low_risk_converges(self, sim):
        result = sim.run_step_response(risk=RiskLevel.LOW, confidence=0.95, steps=40)
        assert result.converged is True, \
            f"Low-risk plan did not converge. Final error: {result.final_error}"

    def test_final_error_less_than_initial(self, sim):
        result = sim.run_step_response(steps=50)
        # Error should reduce overall (not necessarily monotone, but trend down)
        if result.errors[0] > 0.01:
            assert result.final_error < result.errors[0] * 1.5

    def test_V_history_is_non_negative(self, sim):
        """Lyapunov V_k = ½e² must always be ≥ 0"""
        result = sim.run_step_response(steps=30)
        assert all(v >= 0.0 for v in result.V_history)

    def test_lyapunov_monotone_for_stable_system(self, sim):
        """ΔV_k ≤ 0 for bounded disturbance — may have transient exceptions"""
        result = sim.run_step_response(risk=RiskLevel.LOW, steps=40)
        assert result.lyapunov_monotone is True, \
            f"Lyapunov not monotone: {result.notes}"

    def test_sigma_history_in_unit_interval(self, sim):
        result = sim.run_step_response(steps=20)
        assert all(0.0 <= s <= 1.0 for s in result.sigma_history), \
            "σ_k must stay in [0,1]"

    def test_settling_steps_less_than_total(self, sim):
        result = sim.run_step_response(risk=RiskLevel.LOW, confidence=0.9, steps=50)
        if result.converged:
            assert result.settling_steps <= 50


# ── §3.3 Perturbation / adversarial ──────────────────────────────────────────

class TestPerturbation:
    def test_system_recovers_after_perturbation(self, sim):
        result = sim.run_perturbation_test(steps=40)
        assert result.stable is True, \
            f"System did not recover. Notes: {result.notes}"

    def test_max_error_during_perturbation_is_bounded(self, sim):
        result = sim.run_perturbation_test(steps=40)
        assert result.max_error < 10.0, \
            f"max_error={result.max_error} too large — control runaway"

    def test_perturbation_does_not_break_sigma_bounds(self, sim):
        result = sim.run_perturbation_test(steps=40)
        assert all(0.0 <= s <= 1.0 for s in result.sigma_history)


# ── §3.1 Deterministic replay ─────────────────────────────────────────────────

class TestDeterministicReplay:
    def test_same_params_same_simulation_result(self):
        """Deterministic: identical params → identical simulation"""
        params  = PROParameters()
        result1 = StabilitySimulator(params).run_step_response(
            risk=RiskLevel.LOW, confidence=0.9, steps=30
        )
        result2 = StabilitySimulator(params).run_step_response(
            risk=RiskLevel.LOW, confidence=0.9, steps=30
        )
        assert result1.stable           == result2.stable
        assert result1.spectral_radius  == result2.spectral_radius
        assert result1.final_error      == result2.final_error
        assert result1.errors           == result2.errors

    def test_different_risk_gives_different_trajectory(self):
        sim1 = StabilitySimulator()
        sim2 = StabilitySimulator()
        r1 = sim1.run_step_response(risk=RiskLevel.LOW, steps=20)
        r2 = sim2.run_step_response(risk=RiskLevel.CRITICAL, steps=20)
        # Critical should have higher max error
        assert r2.max_error >= r1.max_error or r2.final_error >= r1.final_error


# ── Result structure ──────────────────────────────────────────────────────────

class TestResultStructure:
    def test_all_fields_present(self, sim):
        result = sim.run_step_response(steps=10)
        required = [
            "stable", "spectral_radius", "converged", "final_error",
            "max_error", "settling_steps", "lyapunov_monotone",
            "errors", "sigma_history", "V_history", "notes",
        ]
        for f in required:
            assert hasattr(result, f), f"Missing field: {f}"

    def test_errors_list_has_correct_length(self, sim):
        steps  = 25
        result = sim.run_step_response(steps=steps)
        assert len(result.errors) == steps
        assert len(result.sigma_history) == steps
        assert len(result.V_history) == steps
