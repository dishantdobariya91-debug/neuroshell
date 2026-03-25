"""
CLI configuration persistence.

Gap fix: CLI had no token caching or mode switching.
This provides a ~/.neuroshell/config.json store for:
  - JWT token caching
  - local vs cloud mode
  - last-used user
  - preferences
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any, Dict, Optional

CONFIG_DIR  = Path.home() / ".neuroshell"
CONFIG_FILE = CONFIG_DIR / "config.json"
TOKEN_FILE  = CONFIG_DIR / "tokens.json"


def _ensure_dir():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.chmod(0o700)


# ── Config ────────────────────────────────────────────────────────────────────

def load_config() -> Dict[str, Any]:
    try:
        if CONFIG_FILE.exists():
            return json.loads(CONFIG_FILE.read_text())
    except Exception:
        pass
    return {}


def save_config(data: Dict[str, Any]) -> None:
    _ensure_dir()
    CONFIG_FILE.write_text(json.dumps(data, indent=2))
    CONFIG_FILE.chmod(0o600)


def get_config_value(key: str, default: Any = None) -> Any:
    return load_config().get(key, default)


def set_config_value(key: str, value: Any) -> None:
    config = load_config()
    config[key] = value
    save_config(config)


# ── Token management ──────────────────────────────────────────────────────────

def save_tokens(tokens: Dict[str, Any]) -> None:
    """Save access + refresh tokens to secure local file."""
    _ensure_dir()
    TOKEN_FILE.write_text(json.dumps(tokens, indent=2))
    TOKEN_FILE.chmod(0o600)  # owner-read-only


def load_tokens() -> Optional[Dict[str, Any]]:
    """Load cached tokens, or None if not authenticated."""
    try:
        if TOKEN_FILE.exists():
            return json.loads(TOKEN_FILE.read_text())
    except Exception:
        pass
    return None


def clear_tokens() -> None:
    """Delete cached tokens (logout)."""
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()


def get_access_token() -> Optional[str]:
    tokens = load_tokens()
    return tokens.get("access_token") if tokens else None


def get_refresh_token() -> Optional[str]:
    tokens = load_tokens()
    return tokens.get("refresh_token") if tokens else None


def is_authenticated() -> bool:
    """Check if valid tokens are cached (without validating with server)."""
    token = get_access_token()
    if not token:
        return False
    try:
        from neuroshell.core.security import decode_token
        decode_token(token)
        return True
    except Exception:
        return False


def get_current_user_email() -> Optional[str]:
    tokens = load_tokens()
    if not tokens:
        return None
    return tokens.get("user", {}).get("email")


# ── Mode ──────────────────────────────────────────────────────────────────────

def get_mode() -> str:
    """Return 'local' or 'cloud'."""
    return get_config_value("mode", "local")


def set_mode(mode: str) -> None:
    if mode not in ("local", "cloud"):
        raise ValueError(f"Mode must be 'local' or 'cloud', got: {mode}")
    set_config_value("mode", mode)
