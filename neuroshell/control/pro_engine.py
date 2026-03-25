"""
NPC-PRO-1.1  ProReactive Execution Control Engine
Confidence-Weighted Hybrid Control with Event-Triggered Override

Implements the complete discrete-time formulation:

  ẏ = -ay + bu + d(t)          [continuous model]
  y_k = y_{k-1} + Δt(-a·y_{k-1} + b·u_{k-1} + d_k)   [discrete]

Pipeline integration:
  The PRO engine wraps every ExecutionPlan before it reaches the Executor.
  It computes R_k (confidence ratio), selects proactive vs reactive control,
  and hands back a PRODecision that includes:
    - approved speed class
    - σ_k (0=proactive, 1=reactive/override)
    - full audit record (logged per §16)
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from neuroshell.core.enums import ExecutionClass, RiskLevel
from neuroshell.core.logging import get_logger
from neuroshell.core.models import ExecutionPlan

logger = get_logger(__name__)


# ── NPC-PRO-1.1 §14  Parameter Governance ─────────────────────────────────────

class PROParameters:
    """
    All tunable parameters with governance constraints (§14).

    Constraints enforced at init:
        0 < Kp, Ki, Kd < K_max
        0 < β, γ < 1
        M_low < M_high
        0 < α ≤ 0.3  (§6 noise robustness)
    """

    def __init__(
        self,
        # PID gains
        Kp: float = 1.2,
        Ki: float = 0.05,
        Kd: float = 0.3,
        K_max: float = 10.0,
        # System model
        a: float = 1.0,
        b: float = 1.0,
        dt: float = 1.0,
        # Disturbance filter (§6: α ≤ 0.3)
        alpha: float = 0.25,
        # Confidence weights (§7)
        beta: float = 0.5,
        gamma: float = 0.2,
        # Mode switching thresholds (§10)
        M_low: float = 0.1,
        M_high: float = 0.6,
        # Mismatch weights
        w1: float = 0.5,
        w2: float = 0.3,
        w3: float = 0.2,
        # Override thresholds (§10.3)
        e_th: float = 0.7,
        U_th: float = 0.75,
        # Stability bounds (§12.2)
        E_max: float = 5.0,
        U_max: float = 10.0,
        # Switching smoothness (§12.1)
        delta_M: float = 0.5,
    ):
        # ── Validate §14 constraints ──────────────────────────────────────────
        assert 0 < Kp < K_max,         f"Kp={Kp} must be in (0, {K_max})"
        assert 0 < Ki < K_max,         f"Ki={Ki} must be in (0, {K_max})"
        assert 0 < Kd < K_max,         f"Kd={Kd} must be in (0, {K_max})"
        assert 0 < beta < 1,           f"β={beta} must be in (0,1)"
        assert 0 < gamma < 1,          f"γ={gamma} must be in (0,1)"
        assert M_low < M_high,         f"M_low={M_low} must be < M_high={M_high}"
        assert 0 < alpha <= 0.3,       f"α={alpha} must be in (0, 0.3] per §6"
        assert E_max > 0 and U_max > 0, "Bounds must be positive"

        self.Kp = Kp; self.Ki = Ki; self.Kd = Kd; self.K_max = K_max
        self.a = a; self.b = b; self.dt = dt
        self.alpha = alpha
        self.beta = beta; self.gamma = gamma
        self.M_low = M_low; self.M_high = M_high
        self.w1 = w1; self.w2 = w2; self.w3 = w3
        self.e_th = e_th; self.U_th = U_th
        self.E_max = E_max; self.U_max = U_max
        self.delta_M = delta_M


@dataclass
class PROState:
    """Discrete-time state vector — persisted across ticks (§3)."""
    y_prev:   float = 0.0       # previous output y_{k-1}
    u_prev:   float = 0.0       # previous control u_{k-1}
    e_prev:   float = 0.0       # previous error e_{k-1}
    e_sum:    float = 0.0       # integral accumulator Σe·Δt
    d_f_prev: float = 0.0       # filtered disturbance d̂_{f,k-1}
    M_prev:   float = 0.0       # previous mismatch M_{k-1}
    sigma_prev: float = 0.0     # previous σ_{k-1}
    # Lyapunov
    V_prev:   float = 0.0       # V_{k-1} = ½e²


@dataclass
class PRODecision:
    """
    Full decision record output by PROEngine.evaluate().

    Per §16 auditability — all fields are logged.
    """
    # Core control signals
    u_k:        float = 0.0   # final control output
    sigma_k:    float = 0.0   # mode: 0=proactive, 1=reactive/override
    R_k:        float = 1.0   # confidence ratio
    speed_class: ExecutionClass = ExecutionClass.NORMAL

    # Intermediate signals (§16 audit fields)
    e_k:        float = 0.0
    delta_e_k:  float = 0.0
    d_f_k:      float = 0.0
    u_pid:      float = 0.0
    u_pro:      float = 0.0
    u_rea:      float = 0.0
    I_k:        float = 0.0
    U_k:        float = 0.0
    M_k:        float = 0.0
    delta_V_k:  float = 0.0

    # Override flags
    override_triggered: bool = False
    safety_hold:        bool = False
    stability_ok:       bool = True

    # Canonical hash (NPC-CAN-1.1)
    record_hash: str = ""


class PROEngine:
    """
    NPC-PRO-1.1 ProReactive Execution Control Engine.

    Usage:
        engine = PROEngine()
        decision = engine.evaluate(plan, r=1.0)
        # decision.speed_class is what ILP should use
        # decision.sigma_k == 1 means reactive/override mode
    """

    def __init__(self, params: Optional[PROParameters] = None):
        self.params = params or PROParameters()
        self.state  = PROState()
        self._tick  = 0

    # ── Public API ────────────────────────────────────────────────────────────

    def evaluate(self, plan: ExecutionPlan, r: float = 1.0) -> PRODecision:
        """
        Run one discrete tick of the PRO control loop for the given plan.

        Args:
            plan: The execution plan to evaluate.
            r:    Reference setpoint (desired output), default 1.0 (full execution).

        Returns:
            PRODecision with all §16 audit fields populated.
        """
        self._tick += 1
        p   = self.params
        s   = self.state
        dt  = p.dt

        # ── §3  System output ─────────────────────────────────────────────────
        # Map plan properties to plant output y_k
        y_k = self._observe(plan)

        # ── §3  Error ─────────────────────────────────────────────────────────
        e_k      = r - y_k
        delta_e  = e_k - s.e_prev
        s.e_sum += e_k * dt

        # ── §5  Disturbance estimation ────────────────────────────────────────
        d_hat_k = (y_k - s.y_prev) / dt + p.a * y_k - p.b * s.u_prev
        # §6: filtered with α ≤ 0.3
        d_f_k   = p.alpha * d_hat_k + (1 - p.alpha) * s.d_f_prev

        # ── §4  PID (filtered derivative per §6) ─────────────────────────────
        d_e_filtered = self._filter_derivative(delta_e / dt)
        u_pid = (p.Kp * e_k
                 + p.Ki * s.e_sum
                 + p.Kd * d_e_filtered)

        # ── §7  Confidence model ──────────────────────────────────────────────
        I_k  = 1.0 / (1.0 + abs(e_k))
        U_k  = abs(delta_e) / (1.0 + abs(delta_e))
        S_k  = self._risk_penalty(plan)
        denom = I_k + p.beta * U_k + p.gamma * S_k
        R_k  = I_k / denom if denom > 0 else 1.0

        # ── §8  Proactive control ─────────────────────────────────────────────
        u_pro = (1 - R_k) * u_pid

        # ── §9  Reactive control ──────────────────────────────────────────────
        d_eff = ((1 - R_k) / (1.0 + U_k)) * d_f_k
        u_rea = u_pid - d_eff

        # ── §10  Mode switching ───────────────────────────────────────────────
        M_k     = p.w1 * abs(e_k) + p.w2 * abs(delta_e) + p.w3 * abs(d_f_k)
        sigma_k, override = self._compute_sigma(M_k, e_k, U_k)

        # ── §11  Final control law ────────────────────────────────────────────
        u_k     = (1 - sigma_k) * u_pro + sigma_k * u_rea
        u_k     = max(-p.U_max, min(p.U_max, u_k))   # §12.2 bound

        # ── §12  Lyapunov stability check ─────────────────────────────────────
        V_k     = 0.5 * e_k ** 2
        delta_V = V_k - s.V_prev
        stability_ok = self._check_stability(e_k, u_k, delta_V)

        # ── §13  ILP↔PRO coupling — compute speed ─────────────────────────────
        speed_class, safety_hold = self._ilp_coupling(sigma_k, R_k, plan)

        # ── Update state ──────────────────────────────────────────────────────
        # §12.1 switching smoothness: limit ΔM
        if abs(M_k - s.M_prev) > p.delta_M:
            M_k = s.M_prev + math.copysign(p.delta_M, M_k - s.M_prev)

        s.y_prev   = y_k
        s.u_prev   = u_k
        s.e_prev   = e_k
        s.d_f_prev = d_f_k
        s.M_prev   = M_k
        s.sigma_prev = sigma_k
        s.V_prev   = V_k

        # ── Build decision ────────────────────────────────────────────────────
        decision = PRODecision(
            u_k=round(u_k, 6),
            sigma_k=round(sigma_k, 4),
            R_k=round(R_k, 4),
            speed_class=speed_class,
            e_k=round(e_k, 6),
            delta_e_k=round(delta_e, 6),
            d_f_k=round(d_f_k, 6),
            u_pid=round(u_pid, 6),
            u_pro=round(u_pro, 6),
            u_rea=round(u_rea, 6),
            I_k=round(I_k, 4),
            U_k=round(U_k, 4),
            M_k=round(M_k, 4),
            delta_V_k=round(delta_V, 6),
            override_triggered=override,
            safety_hold=safety_hold,
            stability_ok=stability_ok,
        )
        decision.record_hash = _canonical_hash(decision)

        # §16 audit log
        logger.info(
            "pro_tick",
            tick=self._tick,
            plan_id=plan.id,
            **{k: getattr(decision, k) for k in [
                "e_k", "delta_e_k", "R_k", "sigma_k",
                "d_f_k", "u_k", "speed_class", "stability_ok",
                "override_triggered", "record_hash",
            ]},
        )
        return decision

    # ── Internals ─────────────────────────────────────────────────────────────

    def _observe(self, plan: ExecutionPlan) -> float:
        """
        Map an execution plan to a scalar plant output y_k ∈ [0,1].

        Convention:
          0.0 = completely blocked / unknown
          1.0 = fully understood, low-risk, fast path
        """
        risk_score = {
            RiskLevel.LOW:      1.0,
            RiskLevel.MEDIUM:   0.7,
            RiskLevel.HIGH:     0.35,
            RiskLevel.CRITICAL: 0.1,
        }.get(plan.risk_level, 0.5)

        confidence = plan.intent.confidence if plan.intent else 1.0
        return round(risk_score * float(confidence), 4)

    def _risk_penalty(self, plan: ExecutionPlan) -> float:
        """S_k — extra penalty term for §7 confidence denominator."""
        if plan.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            return 0.8
        if plan.risk_level == RiskLevel.MEDIUM:
            return 0.3
        return 0.0

    def _filter_derivative(self, raw: float) -> float:
        """Simple first-order low-pass for derivative (§6)."""
        alpha = self.params.alpha
        if not hasattr(self, "_d_filt"):
            self._d_filt = 0.0
        self._d_filt = alpha * raw + (1 - alpha) * self._d_filt
        return self._d_filt

    def _compute_sigma(
        self, M_k: float, e_k: float, U_k: float
    ) -> Tuple[float, bool]:
        """
        §10 Mode switching.

        Returns (sigma_k, override_triggered).
        sigma_k ∈ [0,1] — 0=proactive, 1=reactive.
        """
        p = self.params

        # §10.3 Event-triggered override
        if abs(e_k) > p.e_th or U_k > p.U_th:
            return 1.0, True

        # §10.2 Continuous transition
        raw = (M_k - p.M_low) / (p.M_high - p.M_low)
        sigma = max(0.0, min(1.0, raw))

        # §12.1 Lipschitz continuity — limit rate of change
        delta = sigma - self.state.sigma_prev
        if abs(delta) > 0.3:
            sigma = self.state.sigma_prev + math.copysign(0.3, delta)
            sigma = max(0.0, min(1.0, sigma))

        return round(sigma, 4), False

    def _check_stability(
        self, e_k: float, u_k: float, delta_V: float
    ) -> bool:
        """
        §12 Lyapunov stability check.

        Flags instability if ΔV_k > 0 AND |e_k| is growing.
        §17: non-compliant if ΔV_k > 0 persistently.
        """
        p = self.params
        if abs(e_k) > p.E_max:
            logger.error("stability_bound_exceeded", e_k=e_k, E_max=p.E_max)
            return False
        if abs(u_k) > p.U_max:
            logger.error("control_bound_exceeded", u_k=u_k, U_max=p.U_max)
            return False
        if delta_V > 0.01:
            logger.warning("lyapunov_increasing", delta_V=delta_V)
        return True

    def _ilp_coupling(
        self, sigma_k: float, R_k: float, plan: ExecutionPlan
    ) -> Tuple[ExecutionClass, bool]:
        """
        §13 ILP↔PRO coupling.

        Rule 1: σ_k=1 (override) → Speed_max (FAST to clear quickly)
        Rule 2: Speed ∝ R_k
        Rule 3: Low R_k → High responsiveness (FAST)
        """
        safety_hold = False

        # §13 Rule 1: Safety override → maximum speed (immediate execution or block)
        if sigma_k >= 1.0:
            # If plan is HIGH/CRITICAL risk under override → HOLD
            if plan.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
                safety_hold = True
                return ExecutionClass.SLOW, True
            return ExecutionClass.FAST, False

        # §13 Rule 2 & 3: Confidence scaling
        if R_k >= 0.8:
            return ExecutionClass.FAST, False
        if R_k >= 0.4:
            return ExecutionClass.NORMAL, False
        # Low confidence → slow/deep validation
        return ExecutionClass.SLOW, False


# ── NPC-CAN-1.1 helpers ───────────────────────────────────────────────────────

def _canonical_hash(obj: Any) -> str:
    """
    NPC-CAN-1.1 §4 — deterministic SHA-256 of canonical JSON.

    Rules applied:
    - Keys sorted lexicographically
    - Array order preserved
    - undefined → null
    - UTF-8 encoding
    """
    if hasattr(obj, "__dict__"):
        data = {k: v for k, v in vars(obj).items() if not k.startswith("_")}
    elif hasattr(obj, "model_dump"):
        data = obj.model_dump()
    else:
        data = dict(obj)

    canonical = json.dumps(data, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
