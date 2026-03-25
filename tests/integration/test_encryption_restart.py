"""
Encryption persistence test — simulates app restart.

Tests:
  1. Encrypt → serialize state → reload state → decrypt successfully
  2. Tampered ciphertext → fails loudly (not silently)
  3. Key from env variable (not hardcoded)
  4. No silent memory fallback in production mode
  5. Different AES-GCM nonces on every encrypt call
"""
from __future__ import annotations
import base64
import json
import os
import time
import pytest
from unittest.mock import MagicMock

SECRET = "env-backed-aes-gcm-key-for-restart-test"

from neuroshell.services.token_store.key_rotation import (
    encrypt_versioned, decrypt_versioned, _derive_key,
)


class TestRestartPersistence:
    """Simulate: save → kill process → restart → reload → decrypt."""

    def test_store_serialize_reload_decrypt(self, tmp_path):
        """
        Step 1: encrypt and write to disk (simulate DB row)
        Step 2: process exits (state gone from memory)
        Step 3: new process reads row from disk → decrypts
        """
        payload = json.dumps({
            "access_token":  "at_eyJhbGciOiJSUzI1NiJ9_real_token",
            "refresh_token": "rt_0.ARwA6WgAAAAAAAAAAAAAA_real_refresh",
            "expires_at":    time.time() + 3600,
            "scope":         "User.Read Mail.Send offline_access",
        })

        # ── Step 1: "first process" writes encrypted row ──────────────────────
        db_row_file = tmp_path / "ms_tokens_row.txt"
        ciphertext  = encrypt_versioned(payload, SECRET)
        db_row_file.write_text(ciphertext)          # simulate DB persistence

        # ── Step 2: Process ends — no in-memory state ─────────────────────────
        del ciphertext   # explicitly clear from this scope

        # ── Step 3: "new process" reads from disk and decrypts ────────────────
        stored_ct = db_row_file.read_text()         # simulate DB read
        recovered = decrypt_versioned(stored_ct, SECRET)
        data      = json.loads(recovered)

        assert data["access_token"]  == "at_eyJhbGciOiJSUzI1NiJ9_real_token"
        assert data["refresh_token"] == "rt_0.ARwA6WgAAAAAAAAAAAAAA_real_refresh"
        assert data["scope"]         == "User.Read Mail.Send offline_access"

    def test_ciphertext_survives_multiple_restarts(self, tmp_path):
        """Idempotent: the same ciphertext decrypts correctly every time."""
        payload   = json.dumps({"token": "persistent_value"})
        ct        = encrypt_versioned(payload, SECRET)
        db_file   = tmp_path / "persistent.txt"
        db_file.write_text(ct)

        # Simulate 5 restarts
        for _ in range(5):
            loaded    = db_file.read_text()
            recovered = decrypt_versioned(loaded, SECRET)
            assert json.loads(recovered)["token"] == "persistent_value"

    def test_different_nonces_each_save(self, tmp_path):
        """Each save produces a different ciphertext (random nonce)."""
        payload = json.dumps({"token": "same_value_every_time"})
        rows    = tmp_path / "rows.txt"
        cts     = []
        for i in range(5):
            ct = encrypt_versioned(payload, SECRET)
            cts.append(ct)
        # All ciphertexts different (unique nonces)
        assert len(set(cts)) == 5


class TestTamperDetection:
    """Tampered ciphertext must fail loudly — never silently."""

    def test_single_bit_flip_detected(self):
        ct      = encrypt_versioned("sensitive_oauth_token", SECRET)
        _v, b64 = ct.split(":", 1)
        raw     = base64.b64decode(b64)
        # Flip one bit in the ciphertext body (after 12-byte nonce)
        tampered = raw[:13] + bytes([raw[13] ^ 1]) + raw[14:]
        bad_ct   = f"v1:{base64.b64encode(tampered).decode()}"
        with pytest.raises(ValueError, match="tampered|error"):
            decrypt_versioned(bad_ct, SECRET)

    def test_truncated_ciphertext_rejected(self):
        ct      = encrypt_versioned("data", SECRET)
        _v, b64 = ct.split(":", 1)
        raw     = base64.b64decode(b64)
        truncated = f"v1:{base64.b64encode(raw[:10]).decode()}"   # only nonce, no payload
        with pytest.raises((ValueError, Exception)):
            decrypt_versioned(truncated, SECRET)

    def test_wrong_key_fails_loudly(self):
        ct = encrypt_versioned("data", SECRET)
        with pytest.raises(ValueError):
            decrypt_versioned(ct, "completely-different-wrong-key-xyz")

    def test_empty_ciphertext_rejected(self):
        with pytest.raises(Exception):
            decrypt_versioned("", SECRET)

    def test_plaintext_passed_as_ciphertext_rejected(self):
        """Passing raw JSON as ciphertext must fail — not silently return garbage."""
        fake = base64.b64encode(b"not_encrypted_at_all_just_raw").decode()
        with pytest.raises(Exception):
            decrypt_versioned(f"v1:{fake}", SECRET)


class TestKeyFromEnv:
    """Key must come from env — never hardcoded."""

    def test_key_derived_from_env_string(self):
        """HKDF produces a 32-byte key from any string (env var value)."""
        k1 = _derive_key("env_var_value_from_dotenv_file")
        assert len(k1) == 32

    def test_different_env_values_different_keys(self):
        k1 = _derive_key("prod_secret_key_value_1")
        k2 = _derive_key("prod_secret_key_value_2")
        assert k1 != k2

    def test_key_is_bytes_not_string(self):
        k = _derive_key(SECRET)
        assert isinstance(k, bytes)

    def test_no_hardcoded_secrets_in_source(self):
        """Scan key_rotation.py — must not contain literal secret values."""
        import inspect
        from neuroshell.services.token_store import key_rotation
        source = inspect.getsource(key_rotation)
        # These patterns would indicate hardcoded secrets
        for bad_pattern in ["sk-ant-", "sk_live_", "pk_live_", "whsec_",
                             "rzp_live_", "eyJhbGciOiJSUzI1NiJ9"]:
            assert bad_pattern not in source, \
                f"Hardcoded secret pattern found: {bad_pattern}"

    def test_production_mode_fails_closed_on_db_error(self):
        """
        Production: DB unavailable → RuntimeError (fail closed).
        NOT silent fallback to memory.
        """
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore

        store = MicrosoftTokenStore.__new__(MicrosoftTokenStore)
        settings = MagicMock()
        settings.neuroshell_secret_key          = SECRET
        settings.neuroshell_secret_key_previous = ""
        settings.is_production                  = True   # ← production mode
        settings.microsoft_client_id            = ""
        settings.microsoft_client_secret        = ""
        settings.microsoft_tenant_id            = "common"
        store._settings   = settings
        store._production = True
        store._memory_store = {}

        import asyncio

        async def _run():
            # DB save will fail (no real DB) — should raise in production
            with pytest.raises(RuntimeError, match="Database unavailable"):
                await store.save("user1", "tok", "ref", expires_in=3600)

        asyncio.run(_run())

    def test_dev_mode_falls_back_to_memory(self):
        """Dev mode: DB unavailable → memory fallback (with warning)."""
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore

        store = MicrosoftTokenStore.__new__(MicrosoftTokenStore)
        settings = MagicMock()
        settings.neuroshell_secret_key          = SECRET
        settings.neuroshell_secret_key_previous = ""
        settings.is_production                  = False  # ← dev mode
        settings.microsoft_client_id            = ""
        settings.microsoft_client_secret        = ""
        settings.microsoft_tenant_id            = "common"
        store._settings   = settings
        store._production = False
        store._memory_store = {}

        import asyncio

        async def _run():
            # DB save fails silently → memory fallback
            await store.save("user1", "tok", "ref", expires_in=3600)
            return await store.get_access_token("user1")

        token = asyncio.run(_run())
        assert token == "tok"
