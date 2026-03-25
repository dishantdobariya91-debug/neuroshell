"""Tests for Microsoft token store encryption and storage."""
from __future__ import annotations
import pytest
from unittest.mock import patch


@pytest.fixture(autouse=True)
def patch_settings():
    with patch("neuroshell.services.token_store.microsoft_token_store.get_settings") as m:
        m.return_value.neuroshell_secret_key = "test-secret-for-unit-tests-only-32c"
        m.return_value.is_production = False
        m.return_value.microsoft_client_id     = ""
        m.return_value.microsoft_client_secret = ""
        m.return_value.microsoft_tenant_id     = "common"
        yield


class TestEncryptDecrypt:
    def test_encrypt_produces_non_empty_string(self):
        from neuroshell.services.token_store.microsoft_token_store import _encrypt
        assert len(_encrypt("hello world")) > 0

    def test_decrypt_reverses_encrypt(self):
        from neuroshell.services.token_store.microsoft_token_store import _encrypt, _decrypt
        original = '{"access_token": "abc123"}'
        assert _decrypt(_encrypt(original)) == original

    def test_different_plaintexts_give_different_ciphertexts(self):
        from neuroshell.services.token_store.microsoft_token_store import _encrypt
        assert _encrypt("token_one") != _encrypt("token_two")

    def test_encrypted_is_base64(self):
        import base64
        from neuroshell.services.token_store.microsoft_token_store import _encrypt
        base64.b64decode(_encrypt("test"))

    def test_key_is_32_bytes(self):
        from neuroshell.services.token_store.microsoft_token_store import _derive_key
        assert len(_derive_key()) == 32

    def test_key_derivation_is_deterministic(self):
        from neuroshell.services.token_store.microsoft_token_store import _derive_key
        assert _derive_key() == _derive_key()


class TestSaveLoad:
    @pytest.mark.asyncio
    async def test_save_and_retrieve_valid_token(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u1", "access_tok", "refresh_tok", expires_in=3600)
        assert await store.get_access_token("u1") == "access_tok"

    @pytest.mark.asyncio
    async def test_has_token_true_after_save(self, ):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u2", "tok", "ref", expires_in=3600)
        assert await store.has_token("u2") is True

    @pytest.mark.asyncio
    async def test_has_token_false_before_save(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        assert await store.has_token("nobody") is False

    @pytest.mark.asyncio
    async def test_expired_token_returns_none(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u3", "expired", "ref", expires_in=0)
        assert await store.get_access_token("u3") is None

    @pytest.mark.asyncio
    async def test_delete_removes_token(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u4", "tok", "ref")
        await store.delete("u4")
        assert await store.has_token("u4") is False

    @pytest.mark.asyncio
    async def test_save_overwrites_existing(self):
        from neuroshell.services.token_store.microsoft_token_store import MicrosoftTokenStore
        store = MicrosoftTokenStore()
        store._memory_store.clear()
        await store.save("u5", "tok1", "ref1")
        await store.save("u5", "tok2", "ref2")
        assert store._memory_store["u5"]["access_token"] == "tok2"
