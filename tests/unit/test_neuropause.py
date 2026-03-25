"""Unit tests for the NeuroPause engine."""

import pytest
from neuroshell.core.enums import ActionCategory, RiskLevel
from neuroshell.core.errors import NeuroPauseCancelledError
from neuroshell.core.models import ExecutionPlan, ParsedIntent
from neuroshell.pipeline.neuropause import NeuroPauseEngine


def _plan(risk: RiskLevel) -> ExecutionPlan:
    intent = ParsedIntent(raw_input="test", action="test", category=ActionCategory.SHELL)
    return ExecutionPlan(intent=intent, capability="shell", method="run", risk_level=risk)


def test_low_risk_no_pause():
    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.LOW))
    assert gate.should_pause is False


def test_medium_risk_no_pause():
    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.MEDIUM))
    assert gate.should_pause is False


def test_high_risk_pauses():
    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.HIGH))
    assert gate.should_pause is True
    assert gate.delay_seconds > 0


def test_critical_risk_requires_confirm():
    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.CRITICAL))
    assert gate.should_pause is True
    assert gate.require_explicit_confirm is True


def test_gate_cancelled_when_user_declines():
    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.HIGH))
    gate.delay_seconds = 0  # skip sleep for test

    with pytest.raises(NeuroPauseCancelledError):
        engine.execute_gate(gate, confirm_fn=lambda msg: False)


def test_gate_passes_when_user_confirms():
    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.HIGH))
    gate.delay_seconds = 0  # skip sleep for test

    # Should not raise
    engine.execute_gate(gate, confirm_fn=lambda msg: True)


def test_gate_skipped_when_neuropause_disabled():
    import os
    os.environ["NEUROPAUSE_ENABLED"] = "false"
    from neuroshell.core.config import get_settings
    get_settings.cache_clear()

    engine = NeuroPauseEngine()
    gate   = engine.evaluate(_plan(RiskLevel.CRITICAL))
    assert gate.should_pause is False

    os.environ.pop("NEUROPAUSE_ENABLED", None)
    get_settings.cache_clear()
