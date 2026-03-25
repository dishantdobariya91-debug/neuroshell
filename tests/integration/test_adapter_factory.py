"""Integration tests for the adapter factory."""

import platform
import pytest
from neuroshell.adapters.factory import get_platform_adapter, get_platform_name


def test_adapter_returns_correct_type():
    system = platform.system().lower()
    adapter = get_platform_adapter()

    if system == "windows":
        from neuroshell.adapters.windows.adapter import WindowsAdapter
        assert isinstance(adapter, WindowsAdapter)
    elif system == "linux":
        from neuroshell.adapters.linux.adapter import LinuxAdapter
        assert isinstance(adapter, LinuxAdapter)
    elif system == "darwin":
        from neuroshell.adapters.macos.adapter import MacOSAdapter
        assert isinstance(adapter, MacOSAdapter)


def test_adapter_platform_name_matches_os():
    system = platform.system().lower()
    name   = get_platform_name()
    expected = "macos" if system == "darwin" else system
    assert name == expected


def test_adapter_home_directory_exists():
    import os
    adapter = get_platform_adapter()
    home = adapter.get_home_directory()
    assert os.path.isdir(home)


def test_adapter_temp_directory_exists():
    import os
    adapter = get_platform_adapter()
    tmp = adapter.get_temp_directory()
    assert os.path.isdir(tmp)


def test_adapter_shell_executable_exists():
    import os
    adapter = get_platform_adapter()
    shell = adapter.get_shell_executable()
    assert len(shell) > 0


def test_adapter_list_home_directory():
    adapter = get_platform_adapter()
    home    = adapter.get_home_directory()
    entries = adapter.list_directory(home)
    assert isinstance(entries, list)


def test_adapter_check_permissions_returns_dict():
    adapter = get_platform_adapter()
    perms   = adapter.check_permissions()
    assert isinstance(perms, dict)
    assert "platform" in perms
    assert "admin" in perms


def test_adapter_list_processes_returns_list():
    adapter   = get_platform_adapter()
    processes = adapter.list_processes()
    assert isinstance(processes, list)
    assert len(processes) > 0
    assert all(hasattr(p, "pid") for p in processes)


def test_adapter_run_echo_command():
    adapter = get_platform_adapter()
    system  = platform.system().lower()
    cmd     = "echo hello" if system != "windows" else "echo hello"
    result  = adapter.run_shell_command(cmd, timeout=10)
    assert result.exit_code == 0
    assert "hello" in result.stdout.lower()
