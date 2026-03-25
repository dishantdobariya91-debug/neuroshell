"""Tests for token encryption key rotation."""
from __future__ import annotations
import base64, os, pytest

OLD_KEY = "old-secret-key-for-rotation-tests-only"
NEW_KEY = "new-secret-key-for-rotation-tests-only"

# Import functions directly (no settings dependency at module level)
from neuroshell.services.token_store.key_rotation import (
    encrypt_versioned, decrypt_versioned, _derive_key,
)


class TestVersionedEncryption:
    def test_encrypt_produces_versioned_prefix(self):
        assert encrypt_versioned("hello", NEW_KEY).startswith("v1:")

    def test_decrypt_with_current_key(self):
        ct = encrypt_versioned("secret_data", NEW_KEY)
        assert decrypt_versioned(ct, NEW_KEY) == "secret_data"

    def test_decrypt_with_previous_key_during_rotation(self):
        old_ct = encrypt_versioned("old_token_data", OLD_KEY)
        result = decrypt_versioned(old_ct, NEW_KEY, previous_secret=OLD_KEY)
        assert result == "old_token_data"

    def test_decrypt_fails_with_wrong_key_and_no_previous(self):
        ct = encrypt_versioned("data", OLD_KEY)
        with pytest.raises(ValueError):
            decrypt_versioned(ct, NEW_KEY, previous_secret=None)

    def test_decrypt_fails_when_both_keys_wrong(self):
        ct = encrypt_versioned("data", "some_other_key_entirely_different")
        with pytest.raises(ValueError):
            decrypt_versioned(ct, NEW_KEY, previous_secret=OLD_KEY)

    def test_two_encryptions_produce_different_ciphertexts(self):
        ct1 = encrypt_versioned("same", NEW_KEY)
        ct2 = encrypt_versioned("same", NEW_KEY)
        assert ct1 != ct2

    def test_tamper_detection(self):
        ct      = encrypt_versioned("value", NEW_KEY)
        _v, b64 = ct.split(":", 1)
        raw     = base64.b64decode(b64)
        bad     = raw[:10] + bytes([raw[10] ^ 0xFF]) + raw[11:]
        tampered = f"v1:{base64.b64encode(bad).decode()}"
        with pytest.raises(ValueError):
            decrypt_versioned(tampered, NEW_KEY)

    def test_key_derivation_is_deterministic(self):
        assert _derive_key(NEW_KEY) == _derive_key(NEW_KEY)

    def test_different_secrets_give_different_keys(self):
        assert _derive_key(OLD_KEY) != _derive_key(NEW_KEY)

    def test_derived_key_is_32_bytes(self):
        assert len(_derive_key(NEW_KEY)) == 32

    def test_legacy_format_no_version_prefix(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        key   = _derive_key(NEW_KEY)
        nonce = os.urandom(12)
        ct    = AESGCM(key).encrypt(nonce, b"legacy_data", None)
        b64   = base64.b64encode(nonce + ct).decode()
        assert decrypt_versioned(b64, NEW_KEY) == "legacy_data"

    def test_unicode_payload(self):
        payload = '{"token": "héllo 🔐 世界"}'
        assert decrypt_versioned(encrypt_versioned(payload, NEW_KEY), NEW_KEY) == payload

    def test_empty_payload(self):
        assert decrypt_versioned(encrypt_versioned("", NEW_KEY), NEW_KEY) == ""


class TestKeyRotationScript:
    def test_rotate_without_previous_key_skips(self):
        import asyncio
        from unittest.mock import patch

        async def _run():
            with patch("neuroshell.core.config.get_settings") as m:
                m.return_value.neuroshell_secret_key          = NEW_KEY
                m.return_value.neuroshell_secret_key_previous = ""
                from neuroshell.services.token_store.key_rotation import rotate_all_tokens
                return await rotate_all_tokens()

        result = asyncio.run(_run())
        assert result.get("skipped") is True
