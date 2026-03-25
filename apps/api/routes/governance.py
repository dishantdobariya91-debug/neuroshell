"""
/api/v1/governance  — Governance, control, and chain status endpoints.

GET  /governance/status         — ILP / PRO / UGL live status
GET  /governance/chain          — Hash chain integrity report
POST /governance/simulate       — Run NPC-SIM stability simulation
POST /governance/score          — Score a hypothetical plan via UGL
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field
from typing import Optional

from apps.api.deps import CurrentUser
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.models import ApiResponse

router = APIRouter()


class SimulateRequest(BaseModel):
    risk:       str   = "low"
    confidence: float = Field(0.9, ge=0.0, le=1.0)
    steps:      int   = Field(50, ge=5, le=500)
    perturbation_test: bool = False


class ScoreRequest(BaseModel):
    D:     float = Field(0.0, ge=0.0, le=1.0, description="Disorder")
    Phi:   float = Field(1.0, ge=0.0, le=1.0, description="Flow")
    R:     float = Field(1.0, ge=0.0, le=1.0, description="Adaptability")
    Omega: float = Field(0.0, ge=0.0, le=1.0, description="Pressure")
    ilp_pause_ratio: float = Field(0.0, ge=0.0, le=1.0)
    use_chaos_gating: bool = True


@router.get("/status", response_model=ApiResponse)
async def governance_status(user: CurrentUser):
    """Live governance system status."""
    from neuroshell.control.pro_engine import PROParameters
    p = PROParameters()
    return ApiResponse(success=True, data={
        "pro": {
            "version":      "NPC-PRO-1.1",
            "alpha":        p.alpha,
            "e_threshold":  p.e_th,
            "U_threshold":  p.U_th,
            "M_low":        p.M_low,
            "M_high":       p.M_high,
        },
        "ilp": {
            "version":       "NPC-DCS-1.1",
            "fast_threshold": 1.0,
            "slow_threshold": 10.0,
        },
        "ugl": {
            "version":            "UGL-1.1",
            "permit_threshold":   0.25,
            "warning_threshold":  0.50,
        },
        "chain": {
            "version": "NPC-CAN-1.1",
            "algorithm": "SHA-256",
        },
    })


@router.get("/chain", response_model=ApiResponse)
async def chain_status(user: CurrentUser):
    """Hash chain integrity report."""
    from neuroshell.pipeline.executor import Executor
    executor = Executor()
    status   = executor.get_chain_status()
    return ApiResponse(success=True, data={
        "chain": status,
        "spec":  "NPC-CAN-1.1",
    })


@router.post("/simulate", response_model=ApiResponse)
async def run_simulation(body: SimulateRequest, user: CurrentUser):
    """
    Run NPC-SIM-1.1 stability simulation.

    Returns spectral radius, convergence, Lyapunov monotonicity.
    ρ(A) ≥ 1 means DeploymentProhibited.
    """
    from neuroshell.control.simulation import StabilitySimulator
    from neuroshell.core.enums import RiskLevel as RL

    try:
        risk = RL(body.risk.lower())
    except ValueError:
        risk = RL.LOW

    sim = StabilitySimulator()
    if body.perturbation_test:
        result = sim.run_perturbation_test(steps=body.steps)
    else:
        result = sim.run_step_response(
            risk=risk, confidence=body.confidence, steps=body.steps
        )

    return ApiResponse(success=result.stable, data={
        "stable":           result.stable,
        "spectral_radius":  result.spectral_radius,
        "converged":        result.converged,
        "final_error":      result.final_error,
        "max_error":        result.max_error,
        "settling_steps":   result.settling_steps,
        "lyapunov_monotone": result.lyapunov_monotone,
        "notes":            result.notes,
        "deployment_ok":    result.spectral_radius < 1.0,
    })


@router.post("/score", response_model=ApiResponse)
async def ugl_score(body: ScoreRequest, user: CurrentUser):
    """Score a system state via UGL-1.1 governance engine."""
    from neuroshell.governance.ugl import UGLConstants, UGLEngine, UGLRawInputs

    consts = UGLConstants(use_chaos_gating=body.use_chaos_gating)
    engine = UGLEngine(constants=consts)
    inputs = UGLRawInputs(
        D=body.D, Phi=body.Phi, R=body.R, Omega=body.Omega,
        ilp_pause_ratio=body.ilp_pause_ratio,
    )
    score = engine.evaluate(inputs)

    return ApiResponse(success=True, data={
        "C": score.C, "F": score.F,
        "A": score.A, "K": score.K,
        "K_eff": score.K_eff,
        "G": score.G,
        "G_ilp": score.G_ilp,
        "permit":  score.permit,
        "warning": score.warning,
        "record_hash": score.record_hash[:16] + "...",
        "note": "Advisory only. UGL does not grant execution authority. (NPC-CTC-1.1)",
    })
