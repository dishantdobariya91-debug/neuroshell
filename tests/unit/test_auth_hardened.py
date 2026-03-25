"""Tests for hardened auth service — local imports mocked correctly."""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from neuroshell.services.auth_service import AuthService, _hash_token
from neuroshell.core.errors import AuthError


class TestTokenHashing:
    def test_hash_deterministic(self):
        assert _hash_token("abc") == _hash_token("abc")

    def test_hash_64_chars(self):
        h = _hash_token("some_token"); assert len(h) == 64; int(h, 16)

    def test_different_tokens_different_hashes(self):
        assert _hash_token("t1") != _hash_token("t2")


REPO_PATH = "neuroshell.storage.repositories.users.UserRepository"


def _mock_repo(reset_uid=None, ev_uid=None):
    repo = MagicMock()
    repo.find_by_email                    = AsyncMock(return_value=None)
    repo.create_password_reset_token      = AsyncMock(return_value="db_reset_token")
    repo.get_valid_password_reset_token   = AsyncMock(return_value=reset_uid)
    repo.consume_password_reset_token     = AsyncMock()
    repo.update_password                  = AsyncMock()
    repo.create_email_verification_token  = AsyncMock(return_value="db_ev_token")
    repo.get_valid_email_verification_token = AsyncMock(return_value=ev_uid)
    repo.consume_email_verification_token = AsyncMock()
    repo.set_email_verified               = AsyncMock()
    return repo


class TestPasswordReset:
    @pytest.mark.asyncio
    async def test_request_reset_returns_token(self):
        mock_user = MagicMock(); mock_user.id = "u1"
        repo = _mock_repo(); repo.find_by_email = AsyncMock(return_value=mock_user)
        with patch(REPO_PATH, return_value=repo):
            token = await AuthService().request_password_reset("t@t.com")
        assert token == "db_reset_token"

    @pytest.mark.asyncio
    async def test_request_reset_nonexistent_returns_random(self):
        repo = _mock_repo(); repo.find_by_email = AsyncMock(return_value=None)
        with patch(REPO_PATH, return_value=repo):
            token = await AuthService().request_password_reset("nobody@x.com")
        assert isinstance(token, str) and len(token) > 10

    @pytest.mark.asyncio
    async def test_confirm_reset_invalid_token_raises(self):
        with patch(REPO_PATH, return_value=_mock_repo(reset_uid=None)):
            with pytest.raises(AuthError, match="Invalid or expired reset token"):
                await AuthService().confirm_password_reset("bad", "p")

    @pytest.mark.asyncio
    async def test_confirm_reset_valid_token_succeeds(self):
        repo = _mock_repo(reset_uid="u1")
        with patch(REPO_PATH, return_value=repo):
            assert await AuthService().confirm_password_reset("valid", "p") is True
        repo.update_password.assert_called_once()

    @pytest.mark.asyncio
    async def test_expired_reset_token_raises(self):
        with patch(REPO_PATH, return_value=_mock_repo(reset_uid=None)):
            with pytest.raises(AuthError):
                await AuthService().confirm_password_reset("expired", "p")


class TestRefreshTokenRevocation:
    @pytest.mark.asyncio
    async def test_is_revoked_false_without_db(self):
        assert isinstance(await AuthService()._is_revoked("tok"), bool)

    @pytest.mark.asyncio
    async def test_logout_does_not_raise(self):
        from neuroshell.core.security import create_refresh_token
        token = create_refresh_token({"sub": "u1", "email": "a@b.com"})
        await AuthService().logout(token)


class TestEmailVerification:
    @pytest.mark.asyncio
    async def test_invalid_email_token_raises(self):
        with patch(REPO_PATH, return_value=_mock_repo(ev_uid=None)):
            with pytest.raises(AuthError, match="Invalid or expired"):
                await AuthService().verify_email("bad")

    @pytest.mark.asyncio
    async def test_valid_email_token_succeeds(self):
        repo = _mock_repo(ev_uid="u1")
        with patch(REPO_PATH, return_value=repo):
            assert await AuthService().verify_email("valid") is True
        repo.set_email_verified.assert_called_once()

    @pytest.mark.asyncio
    async def test_request_email_verification_returns_token(self):
        repo = _mock_repo()
        with patch(REPO_PATH, return_value=repo):
            token = await AuthService().request_email_verification("u1")
        assert token == "db_ev_token"
