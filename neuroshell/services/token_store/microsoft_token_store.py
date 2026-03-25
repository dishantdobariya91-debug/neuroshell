"""
Microsoft OAuth token storage with AES-256-GCM authenticated encryption.

Security model:
  - Tokens encrypted with AES-256-GCM before DB persistence
  - Key derived via HKDF-SHA256 from app SECRET_KEY
  - Random 12-byte nonce per encryption operation
  - GCM provides both confidentiality AND authenticity (tamper-proof)
  - Production: fail-closed on DB error — no silent memory fallback
  - Development only: memory fallback allowed (NEUROSHELL_ENV != production)
"""

from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from neuroshell.core.config import get_settings
from neuroshell.core.errors import AuthError
from neuroshell.services.token_store.key_rotation import (
    encrypt_versioned, decrypt_versioned
)
from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

# ── Key derivation (HKDF-SHA256) ──────────────────────────────────────────────

def _derive_key() -> bytes:
    """Derive a 32-byte AES key from the app SECRET_KEY via HKDF-SHA256."""
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    settings = get_settings()
    hkdf = HKDF(
        algorithm=SHA256(),
        length=32,
        salt=b"neuroshell-ms-token-store-v1",
        info=b"microsoft-oauth-tokens",
    )
    return hkdf.derive(settings.neuroshell_secret_key.encode("utf-8"))


# ── AES-256-GCM encrypt/decrypt ───────────────────────────────────────────────

def _encrypt(plaintext: str) -> str:
    """
    Encrypt using AES-256-GCM.

    Output format (base64-encoded): nonce(12) || ciphertext || tag(16)
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key   = _derive_key()
    nonce = os.urandom(12)
    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    # nonce + ciphertext(includes GCM tag) → base64
    return base64.b64encode(nonce + ciphertext).decode("ascii")


def _decrypt(ciphertext_b64: str) -> str:
    """Decrypt AES-256-GCM ciphertext. Raises ValueError on tamper/bad key."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    try:
        raw    = base64.b64decode(ciphertext_b64.encode("ascii"))
        nonce  = raw[:12]
        ct     = raw[12:]
        key    = _derive_key()
        aesgcm = AESGCM(key)
        plaintext = aesgcm.decrypt(nonce, ct, None)
        return plaintext.decode("utf-8")
    except InvalidTag:
        raise ValueError("Token decryption failed — data tampered or wrong key")
    except Exception as e:
        raise ValueError(f"Token decryption error: {e}")


# ── Token store ───────────────────────────────────────────────────────────────

class MicrosoftTokenStore:
    """
    Encrypted per-user storage for Microsoft OAuth tokens.

    Production: DB-backed only. Fails closed on storage errors.
    Development: falls back to in-memory if DB unavailable.
    """

    _memory_store: Dict[str, Dict[str, Any]] = {}  # dev fallback only

    def __init__(self):
        self._settings   = get_settings()
        self._production = self._settings.is_production

    # ── Public API ────────────────────────────────────────────────────────────

    async def save(
        self,
        user_id: str,
        access_token: str,
        refresh_token: str,
        expires_in: int = 3600,
        scope: str = "",
    ) -> None:
        payload = json.dumps({
            "access_token":  access_token,
            "refresh_token": refresh_token,
            "expires_at":    time.time() + expires_in,
            "scope":         scope,
            "saved_at":      time.time(),
        })
        encrypted = encrypt_versioned(payload, self._settings.neuroshell_secret_key)

        try:
            await self._db_save(user_id, encrypted)
        except Exception as e:
            if self._production:
                logger.error("ms_token_db_save_failed_production", user_id=user_id, error=str(e))
                raise RuntimeError(
                    "Failed to persist Microsoft token. Database unavailable."
                ) from e
            # Dev-only memory fallback
            logger.warning("ms_token_db_save_failed_using_memory", error=str(e))
            self._memory_store[user_id] = json.loads(payload)

        logger.info("ms_token_saved", user_id=user_id, scope=scope[:40])

    async def get_access_token(self, user_id: str) -> Optional[str]:
        """Return valid access token, auto-refreshing if within 5 minutes of expiry."""
        payload = await self._load(user_id)
        if not payload:
            return None

        expires_at = payload.get("expires_at", 0)
        if time.time() >= expires_at - 300:
            return await self._refresh_token(user_id, payload)

        return payload.get("access_token")

    async def delete(self, user_id: str) -> None:
        """Revoke and delete stored tokens."""
        try:
            await self._db_delete(user_id)
        except Exception as e:
            logger.warning("ms_token_db_delete_failed", error=str(e))
        self._memory_store.pop(user_id, None)
        logger.info("ms_token_deleted", user_id=user_id)

    async def has_token(self, user_id: str) -> bool:
        return (await self._load(user_id)) is not None

    # ── Token refresh ─────────────────────────────────────────────────────────

    async def _refresh_token(
        self, user_id: str, payload: Dict[str, Any]
    ) -> Optional[str]:
        refresh_token = payload.get("refresh_token")
        if not refresh_token:
            return None
        try:
            import httpx
            s = self._settings
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    f"https://login.microsoftonline.com/{s.microsoft_tenant_id}/oauth2/v2.0/token",
                    data={
                        "client_id":     s.microsoft_client_id,
                        "client_secret": s.microsoft_client_secret,
                        "refresh_token": refresh_token,
                        "grant_type":    "refresh_token",
                    },
                )
                if resp.status_code == 200:
                    tokens = resp.json()
                    await self.save(
                        user_id,
                        access_token  = tokens["access_token"],
                        refresh_token = tokens.get("refresh_token", refresh_token),
                        expires_in    = tokens.get("expires_in", 3600),
                        scope         = tokens.get("scope", ""),
                    )
                    return tokens["access_token"]
                elif resp.status_code in (400, 401):
                    # Grant revoked — delete stored token
                    logger.warning("ms_token_grant_revoked", user_id=user_id)
                    await self.delete(user_id)
                    raise AuthError(
                        "Microsoft session revoked. Please reconnect: `neuro auth microsoft`"
                    )
        except AuthError:
            raise
        except Exception as e:
            logger.error("ms_token_refresh_error", user_id=user_id, error=str(e))
        return None

    # ── DB storage ─────────────────────────────────────────────────────────────

    async def _load(self, user_id: str) -> Optional[Dict[str, Any]]:
        try:
            raw = await self._db_load(user_id)
            if raw:
                prev = getattr(self._settings, 'neuroshell_secret_key_previous', None)
                return json.loads(decrypt_versioned(raw,
                    self._settings.neuroshell_secret_key, prev))
        except ValueError as e:
            logger.error("ms_token_decrypt_failed", user_id=user_id, error=str(e))
            await self.delete(user_id)  # tampered — delete
            return None
        except Exception:
            pass
        # Dev fallback only
        if not self._production:
            return self._memory_store.get(user_id)
        return None

    async def _db_save(self, user_id: str, encrypted: str) -> None:
        from neuroshell.storage.db import get_db_session
        from sqlalchemy import text
        async with get_db_session() as db:
            await db.execute(
                text("""
                    INSERT INTO ms_tokens (user_id, encrypted_payload, updated_at)
                    VALUES (:uid, :payload, NOW())
                    ON CONFLICT (user_id) DO UPDATE
                    SET encrypted_payload = :payload, updated_at = NOW()
                """),
                {"uid": user_id, "payload": encrypted},
            )

    async def _db_load(self, user_id: str) -> Optional[str]:
        from neuroshell.storage.db import get_db_session
        from sqlalchemy import text
        async with get_db_session() as db:
            result = await db.execute(
                text("SELECT encrypted_payload FROM ms_tokens WHERE user_id = :uid"),
                {"uid": user_id},
            )
            row = result.fetchone()
            return row[0] if row else None

    async def _db_delete(self, user_id: str) -> None:
        from neuroshell.storage.db import get_db_session
        from sqlalchemy import text
        async with get_db_session() as db:
            await db.execute(
                text("DELETE FROM ms_tokens WHERE user_id = :uid"),
                {"uid": user_id},
            )
