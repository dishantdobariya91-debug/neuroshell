"""Tests for telemetry service — usage analytics, failure tracking."""
from __future__ import annotations
import time
import pytest
from neuroshell.services.telemetry import TelemetryService


@pytest.fixture
def tel():
    t = TelemetryService()
    t._ring.clear()
    return t


class TestRecord:
    def test_record_adds_to_ring(self, tel):
        tel.record("list_directory", "filesystem", "success", 0.1)
        assert len(tel._ring) == 1

    def test_record_stores_correct_fields(self, tel):
        tel.record("kill_process", "process", "blocked", 0.05, risk_level="high")
        e = tel._ring[0]
        assert e["action"] == "kill_process"
        assert e["status"] == "blocked"
        assert e["risk_level"] == "high"

    def test_record_classifies_error(self, tel):
        tel.record("x", "x", "failed", 0.1, error_type="Permission denied by OS")
        assert tel._ring[0]["error_type"] == "permission_denied"

    def test_record_governance_G(self, tel):
        tel.record("x", "x", "success", 0.1, governance_G=0.85)
        assert tel._ring[0]["G"] == 0.85

    def test_ring_bounded_at_max(self, tel):
        tel._MAX_RING = 5
        for i in range(10):
            tel.record(f"action_{i}", "fs", "success", 0.1)
        assert len(tel._ring) == 5

    def test_record_never_raises(self, tel):
        # Should not raise even with bad inputs
        tel.record(None, None, None, None)


class TestSummary:
    def test_empty_summary(self, tel):
        summary = tel.get_summary(hours=24)
        assert summary["total"] == 0

    def test_summary_counts_correctly(self, tel):
        for _ in range(7): tel.record("a", "fs", "success", 0.1)
        for _ in range(3): tel.record("b", "fs", "failed",  0.1)
        s = tel.get_summary(hours=24)
        assert s["total"] == 10
        assert s["success"] == 7
        assert s["failed"]  == 3
        assert abs(s["success_rate"] - 0.7) < 0.01

    def test_summary_top_actions(self, tel):
        for _ in range(5): tel.record("list_directory", "fs", "success", 0.1)
        for _ in range(2): tel.record("kill_process",   "ps", "success", 0.1)
        s = tel.get_summary(hours=24)
        assert s["top_actions"][0][0] == "list_directory"

    def test_summary_duration_percentiles(self, tel):
        durations = [0.1, 0.2, 0.3, 0.5, 1.0, 2.0, 5.0, 8.0, 9.0, 10.0]
        for d in durations:
            tel.record("a", "fs", "success", d)
        s = tel.get_summary(hours=24)
        assert 0 < s["duration_p50_s"] < 10
        assert s["duration_p95_s"] >= s["duration_p50_s"]

    def test_summary_by_category(self, tel):
        tel.record("a", "filesystem", "success", 0.1)
        tel.record("b", "microsoft",  "success", 0.2)
        s = tel.get_summary(hours=24)
        assert "filesystem" in s["by_category"]
        assert "microsoft"  in s["by_category"]

    def test_cutoff_filters_old_events(self, tel):
        # Add old event (2 hours ago)
        tel._ring.append({"ts": time.time() - 7200, "action": "old",
                           "category": "fs", "status": "success",
                           "duration_s": 0.1, "risk_level": "low",
                           "platform": "linux", "exec_class": "fast",
                           "error_type": None, "G": None})
        tel.record("new_action", "fs", "success", 0.1)
        # Only last 1 hour
        s = tel.get_summary(hours=1)
        assert s["total"] == 1
        assert s["top_actions"][0][0] == "new_action"


class TestFailureReport:
    def test_failure_report_only_failures(self, tel):
        tel.record("ok",  "fs", "success", 0.1)
        tel.record("bad", "fs", "failed",  0.1)
        tel.record("blk", "fs", "blocked", 0.1)
        failures = tel.get_failure_report(hours=24)
        assert len(failures) == 2
        for f in failures:
            assert f["status"] in ("failed", "blocked")

    def test_failure_report_ordered_newest_first(self, tel):
        tel.record("first",  "fs", "failed", 0.1)
        time.sleep(0.01)
        tel.record("second", "fs", "failed", 0.1)
        failures = tel.get_failure_report(hours=24)
        assert failures[0]["action"] == "second"


class TestTopCommands:
    def test_top_commands_sorted_by_count(self, tel):
        for _ in range(10): tel.record("popular", "fs", "success", 0.1)
        for _ in range(3):  tel.record("rare",    "fs", "success", 0.1)
        top = tel.get_top_commands(n=5)
        assert top[0]["action"] == "popular"
        assert top[0]["count"] == 10

    def test_success_rate_computed(self, tel):
        for _ in range(8): tel.record("cmd", "fs", "success", 0.1)
        for _ in range(2): tel.record("cmd", "fs", "failed",  0.1)
        top = tel.get_top_commands(n=1)
        assert abs(top[0]["success_rate"] - 0.8) < 0.01


class TestErrorClassification:
    @pytest.mark.parametrize("error,expected", [
        ("Permission denied",           "permission_denied"),
        ("PBAC check failed",           "permission_denied"),
        ("UGL STOP governance blocked", "governance_blocked"),
        ("Microsoft OAuth error",       "ms_auth_required"),
        ("Connection timed out",        "timeout"),
        ("File not found",              "not_found"),
        ("Connection refused to redis", "connection_error"),
        ("quota exceeded this month",   "quota_exceeded"),
        ("Random weird error XYZ",      "other_error"),
        (None,                          None),
    ])
    def test_error_classification(self, tel, error, expected):
        result = tel._classify_error(error)
        assert result == expected
