"""
Token encryption key rotation.

Supports versioned keys so tokens encrypted with old keys
can still be decrypted during a rotation window.

Usage:
    # In .env.prod:
    NEUROSHELL_SECRET_KEY=new-key-here
    NEUROSHELL_SECRET_KEY_PREVIOUS=old-key-here   # optional

    # Then run:
    python -m neuroshell.services.token_store.key_rotation --rotate
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
from typing import Optional

from neuroshell.core.logging import get_logger

logger = get_logger(__name__)

_KEY_VERSION = "v1"   # bump on rotation


def _derive_key(secret: str) -> bytes:
    """HKDF-SHA256 key derivation from a secret string."""
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(
        algorithm=SHA256(), length=32,
        salt=b"neuroshell-ms-token-store-v1",
        info=b"microsoft-oauth-tokens",
    ).derive(secret.encode("utf-8"))


def encrypt_versioned(plaintext: str, secret: str) -> str:
    """Encrypt with version prefix: 'v1:<base64>'"""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key    = _derive_key(secret)
    nonce  = os.urandom(12)
    ct     = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
    b64    = base64.b64encode(nonce + ct).decode("ascii")
    return f"{_KEY_VERSION}:{b64}"


def decrypt_versioned(ciphertext: str, current_secret: str,
                       previous_secret: Optional[str] = None) -> str:
    """
    Decrypt with version awareness.

    Tries current key first, then previous key (rotation window).
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag

    if ":" in ciphertext:
        _version, b64 = ciphertext.split(":", 1)
    else:
        b64 = ciphertext  # legacy format

    raw    = base64.b64decode(b64.encode("ascii"))
    nonce  = raw[:12]
    ct     = raw[12:]

    for secret in filter(None, [current_secret, previous_secret]):
        try:
            key = _derive_key(secret)
            return AESGCM(key).decrypt(nonce, ct, None).decode("utf-8")
        except InvalidTag:
            continue

    raise ValueError("Token decryption failed — invalid key or tampered data")


async def rotate_all_tokens() -> dict:
    """
    Re-encrypt all stored tokens with the new key.

    Run after updating NEUROSHELL_SECRET_KEY.
    Previous key must still be set in NEUROSHELL_SECRET_KEY_PREVIOUS.
    """
    from neuroshell.core.config import get_settings
    from neuroshell.storage.db import get_db_session
    from sqlalchemy import text

    settings = get_settings()
    current  = settings.neuroshell_secret_key
    previous = getattr(settings, "neuroshell_secret_key_previous", None)

    if not previous:
        logger.info("key_rotation_skipped_no_previous_key")
        return {"skipped": True, "reason": "NEUROSHELL_SECRET_KEY_PREVIOUS not set"}

    rotated = 0
    errors  = 0

    async with get_db_session() as db:
        rows = (await db.execute(text(
            "SELECT user_id, encrypted_payload FROM ms_tokens"
        ))).fetchall()

        for user_id, encrypted in rows:
            try:
                plaintext  = decrypt_versioned(encrypted, current, previous)
                re_encrypted = encrypt_versioned(plaintext, current)
                await db.execute(text(
                    "UPDATE ms_tokens SET encrypted_payload=:p WHERE user_id=:uid"
                ), {"p": re_encrypted, "uid": user_id})
                rotated += 1
            except Exception as e:
                logger.error("key_rotation_row_failed", user_id=user_id, error=str(e))
                errors += 1

    logger.info("key_rotation_complete", rotated=rotated, errors=errors)
    return {"rotated": rotated, "errors": errors}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="NeuroShell token key rotation")
    parser.add_argument("--rotate", action="store_true",
                        help="Re-encrypt all stored tokens with new key")
    args = parser.parse_args()
    if args.rotate:
        result = asyncio.run(rotate_all_tokens())
        print(f"Key rotation result: {result}")
    else:
        parser.print_help()
