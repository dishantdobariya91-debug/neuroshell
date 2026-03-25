"""Tests for OAuth CSRF state validation."""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, patch


class TestMicrosoftServiceState:
    def test_get_auth_url_generates_state_if_empty(self):
        from neuroshell.services.microsoft_service import MicrosoftService
        with patch("neuroshell.services.microsoft_service.get_settings") as m:
            m.return_value.microsoft_client_id     = "test_client"
            m.return_value.microsoft_tenant_id     = "common"
            m.return_value.microsoft_redirect_uri  = "http://localhost/cb"
            svc = MicrosoftService()
            url = svc.get_auth_url(state="")
            # Should still include state parameter
            assert "state=" in url

    def test_get_auth_url_uses_provided_state(self):
        from neuroshell.services.microsoft_service import MicrosoftService
        with patch("neuroshell.services.microsoft_service.get_settings") as m:
            m.return_value.microsoft_client_id     = "test_client"
            m.return_value.microsoft_tenant_id     = "common"
            m.return_value.microsoft_redirect_uri  = "http://localhost/cb"
            svc = MicrosoftService()
            url = svc.get_auth_url(state="csrf_test_state_xyz")
            assert "csrf_test_state_xyz" in url

    def test_get_auth_url_includes_all_required_params(self):
        from neuroshell.services.microsoft_service import MicrosoftService
        with patch("neuroshell.services.microsoft_service.get_settings") as m:
            m.return_value.microsoft_client_id     = "client123"
            m.return_value.microsoft_tenant_id     = "common"
            m.return_value.microsoft_redirect_uri  = "http://localhost/cb"
            url = MicrosoftService().get_auth_url(state="s1")
            assert "client_id=client123" in url
            assert "response_type=code" in url
            assert "scope=" in url


class TestAuthServiceOAuthState:
    @pytest.mark.asyncio
    async def test_microsoft_callback_rejects_invalid_state(self):
        from neuroshell.services.auth_service import AuthService
        from neuroshell.core.errors import AuthError
        with patch("neuroshell.storage.repositories.users.UserRepository"
                   ".validate_and_consume_oauth_state",
                   new_callable=AsyncMock, return_value=False):
            with pytest.raises(AuthError, match="Invalid or expired OAuth state"):
                await AuthService().microsoft_callback("valid_code", state="bad_state")

    @pytest.mark.asyncio
    async def test_microsoft_callback_without_state_skips_validation(self):
        """state="" skips CSRF check (for CLI flows before state is added)."""
        from neuroshell.services.auth_service import AuthService
        from neuroshell.core.errors import AuthError
        svc = AuthService()
        # With empty state, it should proceed to MS exchange (which will fail without real code)
        with patch("neuroshell.services.microsoft_service.MicrosoftService.exchange_code",
                   new_callable=AsyncMock, side_effect=AuthError("Invalid code")):
            with pytest.raises(AuthError, match="Invalid code"):
                await svc.microsoft_callback("bad_code", state="")


class TestPasswordResetTokensDB:
    @pytest.mark.asyncio
    async def test_request_reset_calls_repo(self):
        from neuroshell.services.auth_service import AuthService
        from unittest.mock import MagicMock
        mock_user = MagicMock(); mock_user.id = "u1"
        with patch("neuroshell.storage.repositories.users.UserRepository.find_by_email",
                   new_callable=AsyncMock, return_value=mock_user), \
             patch("neuroshell.storage.repositories.users.UserRepository.create_password_reset_token",
                   new_callable=AsyncMock, return_value="db_token_xyz"):
            token = await AuthService().request_password_reset("test@example.com")
            assert token == "db_token_xyz"

    @pytest.mark.asyncio
    async def test_confirm_reset_uses_db_token(self):
        from neuroshell.services.auth_service import AuthService
        with patch("neuroshell.storage.repositories.users.UserRepository"
                   ".get_valid_password_reset_token",
                   new_callable=AsyncMock, return_value="user123"), \
             patch("neuroshell.storage.repositories.users.UserRepository.update_password",
                   new_callable=AsyncMock), \
             patch("neuroshell.storage.repositories.users.UserRepository"
                   ".consume_password_reset_token",
                   new_callable=AsyncMock):
            result = await AuthService().confirm_password_reset("valid_db_token", "newpass")
            assert result is True

    @pytest.mark.asyncio
    async def test_confirm_reset_invalid_db_token_raises(self):
        from neuroshell.services.auth_service import AuthService
        from neuroshell.core.errors import AuthError
        with patch("neuroshell.storage.repositories.users.UserRepository"
                   ".get_valid_password_reset_token",
                   new_callable=AsyncMock, return_value=None):
            with pytest.raises(AuthError, match="Invalid or expired reset token"):
                await AuthService().confirm_password_reset("bad_token", "newpass")

    @pytest.mark.asyncio
    async def test_request_email_verification_creates_token(self):
        from neuroshell.services.auth_service import AuthService
        with patch("neuroshell.storage.repositories.users.UserRepository"
                   ".create_email_verification_token",
                   new_callable=AsyncMock, return_value="ev_token_abc"):
            token = await AuthService().request_email_verification("user1")
            assert token == "ev_token_abc"
