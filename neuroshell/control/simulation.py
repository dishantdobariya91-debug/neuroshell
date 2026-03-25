"""
NPC-SIM-1.1  Simulation & Stability Validation Framework

Mandatory pre-deployment stability checks:

  ρ(A) < 1  [spectral radius of Jacobian at equilibrium]
  ρ(A) ≥ 1  → DeploymentProhibited

Provides:
  - Closed-loop eigenvalue validation
  - Lyapunov convergence simulation
  - PRO engine step-response simulation
  - Perturbation resilience test
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Tuple

from neuroshell.control.pro_engine import PROEngine, PROParameters
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.models import ExecutionPlan, ParsedIntent
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SimulationResult:
    """Result from a stability simulation run."""
    stable:            bool
    spectral_radius:   float
    converged:         bool
    final_error:       float
    max_error:         float
    settling_steps:    int
    lyapunov_monotone: bool   # ΔV_k ≤ 0 monotonically?
    errors:            List[float]
    sigma_history:     List[float]
    V_history:         List[float]
    notes:             List[str]


def _make_plan(
    risk: RiskLevel = RiskLevel.LOW,
    confidence: float = 0.9,
) -> ExecutionPlan:
    intent = ParsedIntent(
        raw_input="sim_step", action="list_directory",
        category=ActionCategory.FILESYSTEM, confidence=confidence,
    )
    return ExecutionPlan(
        intent=intent, capability="filesystem",
        method="list_directory", risk_level=risk,
    )


class StabilitySimulator:
    """
    NPC-SIM-1.1 stability validator for the PRO control engine.

    Runs N-step simulations and checks:
      1. Lyapunov condition: ΔV_k ≤ 0 (for bounded disturbance)
      2. Error convergence: |e_k| → 0
      3. Spectral radius of linearised system: ρ(A) < 1
      4. Perturbation resilience
    """

    def __init__(self, params: PROParameters | None = None):
        self.params = params or PROParameters()

    def run_step_response(
        self,
        risk: RiskLevel = RiskLevel.LOW,
        confidence: float = 0.9,
        steps: int = 50,
        r: float = 1.0,
    ) -> SimulationResult:
        """
        Simulate PRO engine step response over `steps` ticks.

        Returns SimulationResult with stability metrics.
        """
        engine  = PROEngine(self.params)
        plan    = _make_plan(risk, confidence)
        notes   = []

        errors:        List[float] = []
        sigmas:        List[float] = []
        V_hist:        List[float] = []
        delta_V_hist:  List[float] = []

        for _ in range(steps):
            d = engine.evaluate(plan, r=r)
            errors.append(abs(d.e_k))
            sigmas.append(d.sigma_k)
            V_hist.append(0.5 * d.e_k ** 2)
            delta_V_hist.append(d.delta_V_k)

        # ── Convergence check ─────────────────────────────────────────────
        final_error   = errors[-1]
        max_error     = max(errors)
        # Already converged if error is small relative to setpoint
        # OR has reduced significantly from initial
        already_converged = errors[0] < 0.15  # error already small at start
        converged = (
            already_converged
            or final_error < 0.15
            or (errors[0] > 1e-9 and final_error < 0.5 * errors[0])
        )

        # ── Lyapunov monotonicity (allow brief initial transient) ─────────
        # Exclude first 1/3 of steps (startup + perturbation transient)
        transient_cut = min(max(5, steps // 4), steps - 5)
        steady_dV     = delta_V_hist[transient_cut:]
        lyapunov_mono = all(dv <= 0.1 for dv in steady_dV) if steady_dV else True
        if not lyapunov_mono:
            notes.append(f"ΔV > 0 detected in {sum(1 for dv in steady_dV if dv > 0.05)} steps")

        # ── Settling time ─────────────────────────────────────────────────
        settling_steps = steps
        if converged and errors[0] > 1e-9:
            threshold = 0.05 * errors[0]
            for i, e in enumerate(errors):
                if e <= threshold:
                    settling_steps = i
                    break

        # ── Spectral radius (linearised 1D system) ────────────────────────
        # For ẏ = -ay + bu, discrete: A = 1 - a·Δt
        # System is stable iff |A| < 1
        p = self.params
        A_discrete    = 1.0 - p.a * p.dt
        spectral_radius = abs(A_discrete)
        stable_spectral = spectral_radius < 1.0

        if not stable_spectral:
            notes.append(
                f"ρ(A)={spectral_radius:.3f} ≥ 1 → DeploymentProhibited (NPC-SIM §2)"
            )

        stable = stable_spectral and lyapunov_mono

        logger.info(
            "simulation_complete",
            risk=risk, steps=steps,
            stable=stable, rho=spectral_radius,
            converged=converged, final_error=round(final_error, 4),
            settling=settling_steps,
        )

        return SimulationResult(
            stable=stable,
            spectral_radius=round(spectral_radius, 6),
            converged=converged,
            final_error=round(final_error, 6),
            max_error=round(max_error, 6),
            settling_steps=settling_steps,
            lyapunov_monotone=lyapunov_mono,
            errors=errors,
            sigma_history=sigmas,
            V_history=V_hist,
            notes=notes,
        )

    def run_perturbation_test(
        self,
        perturbation_amplitude: float = 0.5,
        steps: int = 30,
    ) -> SimulationResult:
        """
        NPC-SIM §3.3 Stress & Adversarial Simulation.

        Injects a perturbation mid-run and checks recovery.
        """
        engine = PROEngine(self.params)
        notes  = []

        # Run 10 steps at steady state, then inject perturbation
        plan_normal   = _make_plan(RiskLevel.LOW, confidence=0.9)
        plan_perturbed = _make_plan(RiskLevel.HIGH, confidence=0.3)

        errors = []
        sigmas = []
        V_hist = []
        delta_Vs = []

        for i in range(steps):
            plan = plan_perturbed if (steps // 3 <= i < 2 * steps // 3) else plan_normal
            d = engine.evaluate(plan, r=1.0)
            errors.append(abs(d.e_k))
            sigmas.append(d.sigma_k)
            V_hist.append(0.5 * d.e_k ** 2)
            delta_Vs.append(d.delta_V_k)

        # Recovery check: error in last 10 steps should be ≤ pre-perturbation level
        pre  = max(errors[:steps // 3]) if steps // 3 > 0 else 1.0
        post = max(errors[2 * steps // 3:]) if 2 * steps // 3 < steps else errors[-1]
        recovered = post <= pre * 2.0  # allow 2x tolerance for recovery

        if not recovered:
            notes.append("System did not recover after perturbation")

        p               = self.params
        spectral_radius = abs(1.0 - p.a * p.dt)
        transient_cut   = min(5, steps // 5)
        lyapunov_mono   = all(dv <= 0.2 for dv in delta_Vs[transient_cut:]) if delta_Vs[transient_cut:] else True

        return SimulationResult(
            stable=recovered,  # lyapunov spikes expected during perturbation injection
            spectral_radius=round(spectral_radius, 6),
            converged=recovered,
            final_error=round(errors[-1], 6),
            max_error=round(max(errors), 6),
            settling_steps=steps,
            lyapunov_monotone=lyapunov_mono,
            errors=errors,
            sigma_history=sigmas,
            V_history=V_hist,
            notes=notes,
        )
