"""Tests for plugin registry gap fixes: persistent state, validation, error messages."""

from __future__ import annotations

import json
import pytest
from unittest.mock import patch
from pathlib import Path

from neuroshell.plugins.registry import PluginRegistry, _validate_manifest
from neuroshell.plugins.base import PluginManifest
from neuroshell.core.errors import PluginNotFoundError, PluginLoadError


@pytest.fixture(autouse=True)
def fresh_registry(tmp_path):
    """Reset singleton and use tmp state file."""
    PluginRegistry._instance = None
    PluginRegistry._plugins  = {}
    PluginRegistry._states   = {}
    PluginRegistry._loaded   = False
    with patch("neuroshell.plugins.registry.PLUGIN_STATE_FILE",
               tmp_path / ".neuroshell" / "plugins.json"):
        yield
    PluginRegistry._instance = None
    PluginRegistry._plugins  = {}
    PluginRegistry._states   = {}
    PluginRegistry._loaded   = False


class TestManifestValidation:
    def test_valid_manifest_passes(self):
        m = PluginManifest(name="test", version="1.0.0", platforms=["linux"])
        _validate_manifest(m, "test")  # should not raise

    def test_empty_name_raises(self):
        m = PluginManifest(name="", version="1.0.0", platforms=["linux"])
        with pytest.raises(PluginLoadError, match="name is empty"):
            _validate_manifest(m, "test")

    def test_empty_version_raises(self):
        m = PluginManifest(name="test", version="", platforms=["linux"])
        with pytest.raises(PluginLoadError, match="version is empty"):
            _validate_manifest(m, "test")

    def test_empty_platforms_raises(self):
        m = PluginManifest(name="test", version="1.0.0", platforms=[])
        with pytest.raises(PluginLoadError, match="platforms is empty"):
            _validate_manifest(m, "test")


class TestEnableDisableState:
    def test_builtin_plugins_loaded(self):
        reg = PluginRegistry()
        plugins = reg.list_plugins()
        names = [p["name"] for p in plugins]
        assert "filesystem" in names
        assert "process" in names

    def test_disable_plugin(self):
        reg = PluginRegistry()
        ok  = reg.set_enabled("filesystem", False)
        assert ok is True
        assert reg.is_enabled("filesystem") is False

    def test_enable_plugin(self):
        reg = PluginRegistry()
        reg.set_enabled("filesystem", False)
        reg.set_enabled("filesystem", True)
        assert reg.is_enabled("filesystem") is True

    def test_state_persisted_to_file(self, tmp_path):
        state_file = tmp_path / ".neuroshell" / "plugins.json"
        with patch("neuroshell.plugins.registry.PLUGIN_STATE_FILE", state_file):
            reg = PluginRegistry()
            reg.set_enabled("filesystem", False)
            # State file should exist
            assert state_file.exists()
            saved = json.loads(state_file.read_text())
            assert saved.get("filesystem") is False

    def test_disabled_plugin_raises_on_handle(self):
        reg = PluginRegistry()
        reg.set_enabled("filesystem", False)
        with pytest.raises(RuntimeError, match="disabled"):
            reg.handle("filesystem", "list", {})

    def test_unknown_plugin_raises_with_helpful_message(self):
        reg = PluginRegistry()
        with pytest.raises(PluginNotFoundError):
            reg.get_plugin("nonexistent_plugin_xyz")

    def test_is_enabled_false_for_nonexistent_plugin(self):
        reg = PluginRegistry()
        assert reg.is_enabled("i_dont_exist") is False


class TestListPlugins:
    def test_list_returns_all_plugins(self):
        reg     = PluginRegistry()
        plugins = reg.list_plugins()
        assert len(plugins) >= 4  # filesystem, process, reminders, microsoft

    def test_list_includes_enabled_field(self):
        reg = PluginRegistry()
        for p in reg.list_plugins():
            assert "enabled" in p

    def test_list_includes_available_field(self):
        reg = PluginRegistry()
        for p in reg.list_plugins():
            assert "available" in p
