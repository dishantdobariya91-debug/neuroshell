"""
UGL-1.0-SCHEMA-CTS v1.1  Unified Governance Logic

Governance Score:  G = C · F · A · (1 − K_eff)

Where:
    C = Coherence       = 1 − D / (D_max + δ_D)
    F = Flow            = Φ / (Φ_max + δ_Φ)
    A = Adaptability    = R / (R_max + δ_R)
    K = Pressure        = Ω / (Ω_max + δ_Ω)

    K_eff = λ·K + (1−λ)·K²   (chaos gating ON)
    K_eff = K                  (chaos gating OFF)

    G ∈ [0, 1]

UGL is strictly a measurement engine.
UGL SHALL NOT grant execution authority (NPC-CTC-1.1).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Optional

from neuroshell.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class UGLConstants:
    """
    UGL Pack constants block (UGL §3.2).

    Defaults are conservative production-safe values.
    """
    epsilon:          float = 1e-6      # numerical stability floor
    lambda_chaos:     float = 0.7       # chaos gating blend factor λ ∈ [0,1]
    use_chaos_gating: bool  = True
    ilp_enabled:      bool  = True


@dataclass
class UGLNormalization:
    """
    Per-domain normalization parameters (UGL §3.4).
    Hidden stabilizers strictly prohibited.
    """
    D_max: float = 1.0;   D_denom_offset: float = 0.0
    Phi_max: float = 1.0; Phi_denom_offset: float = 0.0
    R_max: float = 1.0;   R_denom_offset: float = 0.0
    Omega_max: float = 1.0; Omega_denom_offset: float = 0.0


@dataclass
class UGLRawInputs:
    """
    Raw domain measurements fed to UGL (§4.1).

    D  = Disorder     (error/failure density)
    Φ  = Flow         (throughput/execution rate)
    R  = Adaptability (system responsiveness)
    Ω  = Pressure     (load / risk pressure)
    """
    D: float = 0.0   # Disorder
    Phi: float = 1.0  # Flow
    R: float = 1.0   # Adaptability
    Omega: float = 0.0  # Pressure

    # Optional ILP inputs (UGL §5)
    ilp_pause_ratio: float = 0.0   # P from ILPEngine
    ilp_R_k: float = 1.0           # R_k from PROEngine


@dataclass
class UGLScore:
    """Full UGL evaluation output."""
    # Normalised components
    C: float = 0.0   # Coherence
    F: float = 0.0   # Flow
    A: float = 0.0   # Adaptability
    K: float = 0.0   # Pressure
    K_eff: float = 0.0

    # Governance score
    G: float = 0.0   # G = C·F·A·(1-K_eff)

    # ILP-modulated score (UGL §5)
    G_ilp: float = 0.0

    # Decision thresholds
    permit:  bool = True    # G above minimum
    warning: bool = False   # G in warning band

    # Canonical hash (NPC-CAN-1.1)
    record_hash: str = ""


class UGLEngine:
    """
    UGL-1.1 Governance scoring engine.

    This is a pure measurement and advisory layer.
    It CANNOT grant or deny execution authority (NPC-CTC-1.1 §3).

    Usage:
        engine = UGLEngine()
        score  = engine.evaluate(inputs)
        # Use score.G and score.permit as advisory inputs
    """

    # Advisory thresholds (not authority decisions)
    PERMIT_THRESHOLD  = 0.25   # G below this → advisory DENY
    WARNING_THRESHOLD = 0.50   # G below this → advisory WARNING

    def __init__(
        self,
        constants: Optional[UGLConstants] = None,
        norm: Optional[UGLNormalization] = None,
    ):
        self.constants = constants or UGLConstants()
        self.norm      = norm      or UGLNormalization()

    def evaluate(self, inputs: UGLRawInputs) -> UGLScore:
        """
        Compute governance score G from raw inputs.

        All intermediate values are clamped to [0,1] per UGL §4.2.
        """
        c = self.constants
        n = self.norm

        # ── §4.2 Normalisation ─────────────────────────────────────────────
        C = 1.0 - self._safe_div(inputs.D,   n.D_max   + n.D_denom_offset)
        F = self._safe_div(inputs.Phi, n.Phi_max + n.Phi_denom_offset)
        A = self._safe_div(inputs.R,   n.R_max   + n.R_denom_offset)
        K = self._safe_div(inputs.Omega, n.Omega_max + n.Omega_denom_offset)

        # Clamp all to [0, 1]
        C, F, A, K = [max(0.0, min(1.0, x)) for x in (C, F, A, K)]

        # ── §4.3 Chaos gating ─────────────────────────────────────────────
        if c.use_chaos_gating:
            K_eff = c.lambda_chaos * K + (1 - c.lambda_chaos) * K ** 2
        else:
            K_eff = K
        K_eff = max(0.0, min(1.0, K_eff))

        # ── §4.4 Governance score ─────────────────────────────────────────
        G = C * F * A * (1.0 - K_eff)
        G = max(0.0, min(1.0, G))

        # ── §5 ILP modulation (advisory, not authority) ───────────────────
        G_ilp = G
        if c.ilp_enabled and inputs.ilp_pause_ratio > 0:
            # ILP signal acts as a confidence weight on G
            ilp_weight = 1.0 - inputs.ilp_pause_ratio * 0.3
            G_ilp = max(0.0, G * ilp_weight)

        # ── Advisory thresholds ───────────────────────────────────────────
        permit  = G >= self.PERMIT_THRESHOLD
        warning = G < self.WARNING_THRESHOLD

        score = UGLScore(
            C=round(C, 4), F=round(F, 4),
            A=round(A, 4), K=round(K, 4),
            K_eff=round(K_eff, 4),
            G=round(G, 4),
            G_ilp=round(G_ilp, 4),
            permit=permit,
            warning=warning,
        )
        score.record_hash = _ugl_hash(score)

        logger.info(
            "ugl_score",
            C=score.C, F=score.F, A=score.A, K=score.K,
            G=score.G, G_ilp=score.G_ilp,
            permit=score.permit, warning=score.warning,
            hash=score.record_hash[:12],
        )
        return score

    # ── Helpers ───────────────────────────────────────────────────────────────

    def from_plan(
        self,
        plan,            # ExecutionPlan
        ilp_result=None, # ILPResult
        pro_decision=None, # PRODecision
    ) -> UGLRawInputs:
        """
        Derive UGLRawInputs from a pipeline execution plan.

        This gives UGL enough signal to score even without
        external domain telemetry.
        """
        from neuroshell.core.enums import RiskLevel

        # D: disorder = inverse of AI parse confidence
        D = 1.0 - float(plan.intent.confidence if plan.intent else 0.5)

        # Φ: flow = execution speed class mapped to [0,1]
        from neuroshell.core.enums import ExecutionClass
        Phi = {
            ExecutionClass.FAST:   1.0,
            ExecutionClass.NORMAL: 0.6,
            ExecutionClass.SLOW:   0.3,
        }.get(plan.execution_class, 0.5)

        # R: adaptability = 1 - normalised estimated duration
        dur = plan.estimated_duration_seconds or 1.0
        R = max(0.0, 1.0 - min(1.0, dur / 20.0))

        # Ω: pressure = risk level
        Omega = {
            RiskLevel.LOW:      0.1,
            RiskLevel.MEDIUM:   0.35,
            RiskLevel.HIGH:     0.7,
            RiskLevel.CRITICAL: 1.0,
        }.get(plan.risk_level, 0.3)

        return UGLRawInputs(
            D=D, Phi=Phi, R=R, Omega=Omega,
            ilp_pause_ratio=ilp_result.pause_ratio if ilp_result else 0.0,
            ilp_R_k=pro_decision.R_k if pro_decision else 1.0,
        )

    @staticmethod
    def _safe_div(numerator: float, denominator: float) -> float:
        """Division with numerical stability floor."""
        return numerator / max(denominator, 1e-9)


def _ugl_hash(score: UGLScore) -> str:
    data = {k: v for k, v in vars(score).items() if k != "record_hash"}
    canonical = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()
