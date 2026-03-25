"""
Real encrypt → store → decrypt integration tests (no live DB).

Validates the complete token storage pipeline:
  - AES-256-GCM encrypt → ciphertext
  - ciphertext → decrypt → original plaintext
  - tamper detection
  - wrong key rejection
  - multi-user isolation
  - key rotation round-trip
"""
from __future__ import annotations
import base64, json, time, pytest
from unittest.mock import AsyncMock, patch, MagicMock

# Use fixed test keys — never hardcoded in production, always from env
SECRET  = "test-integration-secret-key-32characters"
OLD_KEY = "old-test-key-for-rotation-integration-xy"
NEW_KEY = "new-test-key-for-rotation-integration-xy"

TOKEN_PAYLOAD = {
    "access_token":  "eyJhbGciOiJSUzI1NiJ9.test_access_token_value",
    "refresh_token": "0.test_refresh_token_longer_value_here_xyz",
    "expires_at":    time.time() + 3600,
    "scope":         "User.Read Mail.Send Calendars.ReadWrite offline_access",
}


# Import functions directly — they accept secrets as arguments, no global state
from neuroshell.services.token_store.key_rotation import (
    encrypt_versioned, decrypt_versioned, _derive_key,
)


class TestEncryptStoreDecryptCycle:
    def test_full_encrypt_decrypt_roundtrip(self):
        raw      = json.dumps(TOKEN_PAYLOAD)
        ct       = encrypt_versioned(raw, SECRET)
        plain    = decrypt_versioned(ct, SECRET)
        recovered = json.loads(plain)
        assert recovered["access_token"]  == TOKEN_PAYLOAD["access_token"]
        assert recovered["refresh_token"] == TOKEN_PAYLOAD["refresh_token"]
        assert recovered["scope"]         == TOKEN_PAYLOAD["scope"]

    def test_ciphertext_does_not_contain_plaintext(self):
        raw = json.dumps(TOKEN_PAYLOAD)
        ct  = encrypt_versioned(raw, SECRET)
        assert TOKEN_PAYLOAD["access_token"]  not in ct
        assert TOKEN_PAYLOAD["refresh_token"] not in ct

    def test_two_encryptions_unique_ciphertexts(self):
        raw = json.dumps(TOKEN_PAYLOAD)
        assert encrypt_versioned(raw, SECRET) != encrypt_versioned(raw, SECRET)

    def test_tamper_detection(self):
        ct      = encrypt_versioned(json.dumps(TOKEN_PAYLOAD), SECRET)
        _v, b64 = ct.split(":", 1)
        raw     = base64.b64decode(b64)
        tampered = f"v1:{base64.b64encode(raw[:20] + bytes([raw[20] ^ 0xFF]) + raw[21:]).decode()}"
        with pytest.raises(ValueError):
            decrypt_versioned(tampered, SECRET)

    def test_wrong_key_raises(self):
        ct = encrypt_versioned("sensitive", SECRET)
        with pytest.raises(ValueError, match="invalid key|tampered"):
            decrypt_versioned(ct, "completely-wrong-key-that-will-never-match-xy")

    def test_version_prefix_present(self):
        assert encrypt_versioned("test", SECRET).startswith("v1:")

    def test_unicode_payload_roundtrip(self):
        payload = json.dumps({"token": "hello 🔐 wörld", "user": "用户@test.com"})
        assert decrypt_versioned(encrypt_versioned(payload, SECRET), SECRET) == payload

    def test_empty_payload_roundtrip(self):
        assert decrypt_versioned(encrypt_versioned("", SECRET), SECRET) == ""

    def test_large_payload_roundtrip(self):
        large = json.dumps({"data": "x" * 5000, "token": "abc"})
        assert decrypt_versioned(encrypt_versioned(large, SECRET), SECRET) == large

    def test_key_derivation_32_bytes(self):
        assert len(_derive_key(SECRET)) == 32

    def test_key_derivation_deterministic(self):
        assert _derive_key(SECRET) == _derive_key(SECRET)

    def test_different_secrets_give_different_keys(self):
        assert _derive_key(OLD_KEY) != _derive_key(NEW_KEY)


class TestMemoryStorePath:
    """Tests using MicrosoftTokenStore with mocked settings (dev/memory mode)."""

    def _make_store(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore.__new__(MicrosoftTokenStore)
        settings = MagicMock()
        settings.neuroshell_secret_key          = SECRET
        settings.neuroshell_secret_key_previous = ""
        settings.is_production                  = False
        settings.microsoft_client_id            = ""
        settings.microsoft_client_secret        = ""
        settings.microsoft_tenant_id            = "common"
        store._settings   = settings
        store._production = False
        store._memory_store = {}
        return store

    @pytest.mark.asyncio
    async def test_save_and_retrieve(self):
        store = self._make_store()
        await store.save("user1", "my_access_token", "my_refresh_token", expires_in=3600)
        assert await store.get_access_token("user1") == "my_access_token"

    @pytest.mark.asyncio
    async def test_multi_user_isolation(self):
        store = self._make_store()
        await store.save("alice", "alice_token", "alice_ref", expires_in=3600)
        await store.save("bob",   "bob_token",   "bob_ref",   expires_in=3600)
        assert await store.get_access_token("alice") == "alice_token"
        assert await store.get_access_token("bob")   == "bob_token"
        assert store._memory_store["alice"]["access_token"] != "bob_token"

    @pytest.mark.asyncio
    async def test_expired_token_returns_none(self):
        store  = self._make_store()
        await store.save("user2", "expired_tok", "ref", expires_in=-10)
        result = await store.get_access_token("user2")
        assert result is None   # refresh fails (no real MS creds)

    @pytest.mark.asyncio
    async def test_delete_clears_user_data(self):
        store = self._make_store()
        await store.save("user3", "tok", "ref", expires_in=3600)
        assert await store.has_token("user3") is True
        await store.delete("user3")
        assert await store.has_token("user3") is False
        assert "user3" not in store._memory_store

    @pytest.mark.asyncio
    async def test_has_token_false_before_save(self):
        store = self._make_store()
        assert await store.has_token("nonexistent_user") is False

    @pytest.mark.asyncio
    async def test_overwrite_replaces_token(self):
        store = self._make_store()
        await store.save("user4", "tok1", "ref1", expires_in=3600)
        await store.save("user4", "tok2", "ref2", expires_in=3600)
        assert await store.get_access_token("user4") == "tok2"


class TestKeyRotationRoundtrip:
    def test_rotation_window_decrypt_old_token(self):
        """Token encrypted with OLD key still decrypts during rotation window."""
        old_ct    = encrypt_versioned(json.dumps(TOKEN_PAYLOAD), OLD_KEY)
        recovered = decrypt_versioned(old_ct, NEW_KEY, previous_secret=OLD_KEY)
        data      = json.loads(recovered)
        assert data["access_token"] == TOKEN_PAYLOAD["access_token"]

    def test_new_tokens_only_need_new_key(self):
        ct = encrypt_versioned("post_rotation_data", NEW_KEY)
        assert decrypt_versioned(ct, NEW_KEY) == "post_rotation_data"

    def test_rotation_fails_without_previous_key(self):
        old_ct = encrypt_versioned("data", OLD_KEY)
        with pytest.raises(ValueError):
            decrypt_versioned(old_ct, NEW_KEY, previous_secret=None)

    def test_rotation_preserves_unicode(self):
        payload = json.dumps({"token": "rotate 🔄 wörld", "user": "用户@test.com"})
        old_ct  = encrypt_versioned(payload, OLD_KEY)
        assert decrypt_versioned(old_ct, NEW_KEY, previous_secret=OLD_KEY) == payload

    def test_skip_rotation_without_previous_key(self):
        """rotate_all_tokens returns skipped when no previous key configured."""
        import asyncio
        async def _run():
            with patch("neuroshell.core.config.get_settings") as m:
                m.return_value.neuroshell_secret_key          = NEW_KEY
                m.return_value.neuroshell_secret_key_previous = ""
                from neuroshell.services.token_store.key_rotation import rotate_all_tokens
                return await rotate_all_tokens()
        result = asyncio.run(_run())
        assert result.get("skipped") is True
