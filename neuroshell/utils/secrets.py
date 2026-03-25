"""
Secret masking — prevents tokens/passwords from appearing in logs or CLI output.
"""
from __future__ import annotations
import re
from typing import Any

# Patterns that must NEVER appear in logs
_SECRET_KEYS = {
    "password", "token", "secret", "api_key", "apikey",
    "access_token", "refresh_token", "private_key", "credential",
    "smtp_password", "stripe_secret", "razorpay_key_secret",
    "neuroshell_secret_key", "jwt_secret_key", "webhook_secret",
}

def mask(value: str, visible: int = 4) -> str:
    """Show only first N chars, mask the rest."""
    if not value or len(value) <= visible:
        return "****"
    return value[:visible] + "****"

def mask_dict(data: dict) -> dict:
    """Recursively mask secret values in a dict."""
    out = {}
    for k, v in data.items():
        if any(s in k.lower() for s in _SECRET_KEYS):
            out[k] = mask(str(v)) if v else ""
        elif isinstance(v, dict):
            out[k] = mask_dict(v)
        else:
            out[k] = v
    return out

def safe_log_value(key: str, value: Any) -> Any:
    """Return masked value if key looks like a secret."""
    if any(s in str(key).lower() for s in _SECRET_KEYS):
        return mask(str(value)) if value else ""
    return value

def scrub_env_for_logs(env_dict: dict) -> dict:
    """Prepare env vars dict safe for logging."""
    return mask_dict(env_dict)
