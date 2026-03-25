"""Tests for AES-256-GCM token encryption."""
from __future__ import annotations
import pytest
from unittest.mock import patch


@pytest.fixture(autouse=True)
def patch_settings():
    with patch("neuroshell.services.token_store.microsoft_token_store.get_settings") as m:
        m.return_value.neuroshell_secret_key = "test-secret-key-for-unit-tests-only-32"
        m.return_value.is_production = False
        m.return_value.microsoft_client_id     = ""
        m.return_value.microsoft_client_secret = ""
        m.return_value.microsoft_tenant_id     = "common"
        yield


from neuroshell.services.token_store.microsoft_token_store import _encrypt, _decrypt, _derive_key


class TestAESGCMEncryption:
    def test_key_is_32_bytes(self):
        assert len(_derive_key()) == 32

    def test_key_is_deterministic(self):
        assert _derive_key() == _derive_key()

    def test_encrypt_produces_base64(self):
        import base64
        ct = _encrypt("hello world")
        base64.b64decode(ct)  # must not raise

    def test_encrypt_length_reasonable(self):
        # nonce(12) + data + GCM tag(16) + base64 overhead
        ct = _encrypt("test")
        assert len(ct) > 40

    def test_different_encryptions_are_unique(self):
        # GCM uses random nonce — same plaintext → different ciphertext each time
        ct1 = _encrypt("same data")
        ct2 = _encrypt("same data")
        assert ct1 != ct2   # random nonce guarantees this

    def test_decrypt_reverses_encrypt(self):
        original = '{"access_token": "abc123", "refresh_token": "xyz"}'
        assert _decrypt(_encrypt(original)) == original

    def test_decrypt_detects_tampering(self):
        import base64
        ct  = _encrypt("sensitive data")
        raw = base64.b64decode(ct)
        # Flip a byte in the ciphertext body
        tampered = raw[:15] + bytes([raw[15] ^ 0xFF]) + raw[16:]
        with pytest.raises(ValueError, match="tampered|error"):
            _decrypt(base64.b64encode(tampered).decode())

    def test_wrong_key_raises(self):
        ct = _encrypt("secret")
        # Use different key
        with patch("neuroshell.services.token_store.microsoft_token_store.get_settings") as m:
            m.return_value.neuroshell_secret_key = "completely-different-key-xyz-9999"
            m.return_value.is_production = False
            with pytest.raises(ValueError):
                _decrypt(ct)

    def test_encrypt_unicode(self):
        text = '{"message": "héllo wörld 🔐"}'
        assert _decrypt(_encrypt(text)) == text

    def test_encrypt_empty_string(self):
        assert _decrypt(_encrypt("")) == ""

    def test_encrypt_large_payload(self):
        large = "x" * 10_000
        assert _decrypt(_encrypt(large)) == large


class TestTokenStoreSaveLoad:
    @pytest.mark.asyncio
    async def test_save_and_retrieve_valid_token(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u1", "access_tok", "refresh_tok", expires_in=3600)
        token = await store.get_access_token("u1")
        assert token == "access_tok"

    @pytest.mark.asyncio
    async def test_expired_token_returns_none(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u2", "expired", "ref", expires_in=0)
        # expires_at is in the past → refresh → fail (no MS creds) → None
        token = await store.get_access_token("u2")
        assert token is None

    @pytest.mark.asyncio
    async def test_delete_removes_token(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u3", "tok", "ref", expires_in=3600)
        await store.delete("u3")
        assert await store.has_token("u3") is False
