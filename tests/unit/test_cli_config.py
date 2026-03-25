"""Tests for CLI config persistence and token management."""

from __future__ import annotations
import json
import pytest
from pathlib import Path
from unittest.mock import patch


# Patch CONFIG_DIR to a temp location for all tests
@pytest.fixture(autouse=True)
def temp_config_dir(tmp_path):
    with patch("neuroshell.utils.cli_config.CONFIG_DIR", tmp_path / ".neuroshell"), \
         patch("neuroshell.utils.cli_config.CONFIG_FILE", tmp_path / ".neuroshell" / "config.json"), \
         patch("neuroshell.utils.cli_config.TOKEN_FILE",  tmp_path / ".neuroshell" / "tokens.json"):
        yield tmp_path / ".neuroshell"


from neuroshell.utils.cli_config import (
    load_config, save_config, get_config_value, set_config_value,
    save_tokens, load_tokens, clear_tokens, get_access_token,
    get_refresh_token, is_authenticated, get_current_user_email,
    get_mode, set_mode,
)


class TestConfig:
    def test_load_config_returns_empty_if_no_file(self):
        assert load_config() == {}

    def test_save_and_load_config(self):
        save_config({"key": "value", "number": 42})
        config = load_config()
        assert config["key"] == "value"
        assert config["number"] == 42

    def test_get_set_config_value(self):
        set_config_value("mode", "cloud")
        assert get_config_value("mode") == "cloud"

    def test_get_config_default(self):
        assert get_config_value("nonexistent", default="fallback") == "fallback"


class TestTokens:
    def test_load_tokens_none_when_empty(self):
        assert load_tokens() is None

    def test_save_and_load_tokens(self):
        tokens = {"access_token": "access123", "refresh_token": "refresh456",
                  "user": {"email": "test@example.com"}}
        save_tokens(tokens)
        loaded = load_tokens()
        assert loaded["access_token"] == "access123"

    def test_get_access_token_none_when_empty(self):
        assert get_access_token() is None

    def test_get_access_token_returns_stored(self):
        save_tokens({"access_token": "mytoken", "refresh_token": "myrefresh"})
        assert get_access_token() == "mytoken"

    def test_get_refresh_token_returns_stored(self):
        save_tokens({"access_token": "a", "refresh_token": "myrefresh"})
        assert get_refresh_token() == "myrefresh"

    def test_clear_tokens_removes_file(self, temp_config_dir):
        save_tokens({"access_token": "x"})
        clear_tokens()
        assert load_tokens() is None

    def test_get_current_user_email(self):
        save_tokens({"access_token": "t", "user": {"email": "user@test.com"}})
        assert get_current_user_email() == "user@test.com"

    def test_get_current_user_email_none_when_no_tokens(self):
        assert get_current_user_email() is None


class TestAuthentication:
    def test_is_authenticated_false_when_no_tokens(self):
        assert is_authenticated() is False

    def test_is_authenticated_false_with_invalid_token(self):
        save_tokens({"access_token": "not_a_valid_jwt"})
        assert is_authenticated() is False

    def test_is_authenticated_true_with_valid_token(self):
        from neuroshell.core.security import create_access_token
        token = create_access_token({"sub": "user1", "email": "a@b.com"})
        save_tokens({"access_token": token, "user": {"email": "a@b.com"}})
        assert is_authenticated() is True


class TestMode:
    def test_default_mode_is_local(self):
        assert get_mode() == "local"

    def test_set_mode_cloud(self):
        set_mode("cloud")
        assert get_mode() == "cloud"

    def test_set_mode_local(self):
        set_mode("local")
        assert get_mode() == "local"

    def test_invalid_mode_raises(self):
        with pytest.raises(ValueError):
            set_mode("enterprise_turbo")
