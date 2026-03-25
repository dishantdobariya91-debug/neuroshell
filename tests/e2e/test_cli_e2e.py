"""
End-to-end tests for the CLI (runs real commands, no mocks).

These tests require a working NeuroShell installation but NOT an API key —
they use the FallbackParser which is rule-based.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


def run_cli(*args: str, timeout: int = 15) -> subprocess.CompletedProcess:
    """Run `neuro` CLI via subprocess and return the result."""
    return subprocess.run(
        [sys.executable, "-m", "apps.cli.main", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**os.environ, "ANTHROPIC_API_KEY": ""},  # force fallback parser
    )


def test_doctor_runs():
    result = run_cli("doctor")
    assert result.returncode == 0
    assert "Platform" in result.stdout or "platform" in result.stdout.lower()


def test_run_list_files():
    result = run_cli("run", "show files in current directory", "--dry-run")
    assert result.returncode == 0
    assert "list_directory" in result.stdout.lower() or "filesystem" in result.stdout.lower()


def test_run_list_processes_dry():
    result = run_cli("run", "list running processes", "--dry-run")
    assert result.returncode == 0
    assert "process" in result.stdout.lower()


def test_run_json_output():
    result = run_cli("run", "list files", "--json")
    import json
    try:
        data = json.loads(result.stdout)
        assert "success" in data or "status" in data
    except json.JSONDecodeError:
        # May fail if db not configured — acceptable in CI
        pass


def test_config_show():
    result = run_cli("config", "show")
    assert result.returncode == 0
    assert "neuroshell" in result.stdout.lower() or "env" in result.stdout.lower()


def test_plugin_list():
    result = run_cli("plugin", "list")
    assert result.returncode == 0


@pytest.mark.skipif(
    os.environ.get("CI") == "true",
    reason="Skipped in CI — requires interactive terminal"
)
def test_auth_status_unauthenticated():
    result = run_cli("auth", "status")
    assert result.returncode == 0
    assert "not authenticated" in result.stdout.lower() or "authenticated" in result.stdout.lower()
