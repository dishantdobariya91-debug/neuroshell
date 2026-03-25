"""Tests for process capability gap fixes: safe kill, protected processes."""

from __future__ import annotations

import pytest
from neuroshell.capabilities.process import ProcessCapability, PROTECTED_PIDS, PROTECTED_NAMES


@pytest.fixture
def cap():
    return ProcessCapability()


class TestProtectedPIDs:
    def test_pid_zero_raises_permission_error(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        adapter = get_platform_adapter()
        with pytest.raises(PermissionError, match="protected system process"):
            cap._kill(adapter, {"pid": 0})

    def test_pid_one_raises_permission_error(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        import platform
        if platform.system().lower() == "windows":
            pytest.skip("PID 1 is not protected on Windows in the same way")
        adapter = get_platform_adapter()
        with pytest.raises(PermissionError, match="protected system process"):
            cap._kill(adapter, {"pid": 1})

    def test_protected_pids_non_empty(self):
        assert len(PROTECTED_PIDS) > 0
        assert 0 in PROTECTED_PIDS

    def test_protected_names_non_empty(self):
        assert len(PROTECTED_NAMES) > 0
        assert "systemd" in PROTECTED_NAMES or "init" in PROTECTED_NAMES


class TestListProcesses:
    def test_list_returns_processes(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        result = cap._list(get_platform_adapter(), {})
        assert result["count"] > 0

    def test_list_sorted_by_cpu(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        result = cap._list(get_platform_adapter(), {})
        procs = result["processes"]
        # First entry should have cpu >= last entry (descending sort)
        if len(procs) >= 2:
            assert procs[0]["cpu_percent"] >= procs[-1]["cpu_percent"]

    def test_list_capped_at_100(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        result = cap._list(get_platform_adapter(), {})
        assert len(result["processes"]) <= 100

    def test_name_filter_works(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        result = cap._list(get_platform_adapter(), {"name": "python"})
        for p in result["processes"]:
            assert "python" in p["name"].lower()


class TestDispatch:
    def test_unknown_method_raises(self, cap):
        from neuroshell.adapters.factory import get_platform_adapter
        with pytest.raises(ValueError, match="Unknown process method"):
            cap.handle("fly_to_moon", {})
