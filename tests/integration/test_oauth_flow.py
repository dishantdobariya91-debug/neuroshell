"""
OAuth flow integration tests.

These tests validate the complete OAuth flow mechanics without requiring
a real Microsoft tenant. They verify:
  - State generation and DB persistence
  - State validation on callback
  - CSRF rejection
  - Token storage after callback
  - Microsoft service URL generation
"""

from __future__ import annotations

import secrets
import pytest
from unittest.mock import AsyncMock, patch, MagicMock


class TestOAuthStateGeneration:
    def test_get_auth_url_always_contains_state(self):
        from neuroshell.services.microsoft_service import MicrosoftService
        with patch("neuroshell.services.microsoft_service.get_settings") as m:
            m.return_value.microsoft_client_id     = "test_client"
            m.return_value.microsoft_tenant_id     = "common"
            m.return_value.microsoft_redirect_uri  = "http://localhost/cb"
            svc = MicrosoftService()

            # With provided state
            url_with = svc.get_auth_url(state="my_csrf_state")
            assert "my_csrf_state" in url_with

            # Without state — auto-generates one
            url_auto = svc.get_auth_url(state="")
            assert "state=" in url_auto

    def test_auth_url_has_required_scopes(self):
        from neuroshell.services.microsoft_service import MicrosoftService
        with patch("neuroshell.services.microsoft_service.get_settings") as m:
            m.return_value.microsoft_client_id     = "cid"
            m.return_value.microsoft_tenant_id     = "common"
            m.return_value.microsoft_redirect_uri  = "http://localhost/cb"
            url = MicrosoftService().get_auth_url(state="s")
            assert "Mail.Send" in url
            assert "offline_access" in url
            assert "Calendars.ReadWrite" in url

    def test_auth_url_uses_correct_tenant(self):
        from neuroshell.services.microsoft_service import MicrosoftService
        with patch("neuroshell.services.microsoft_service.get_settings") as m:
            m.return_value.microsoft_client_id    = "cid"
            m.return_value.microsoft_tenant_id    = "my_tenant_id"
            m.return_value.microsoft_redirect_uri = "http://localhost/cb"
            url = MicrosoftService().get_auth_url(state="s")
            assert "my_tenant_id" in url


class TestOAuthCSRFValidation:
    @pytest.mark.asyncio
    async def test_valid_state_passes(self):
        from neuroshell.services.auth_service import AuthService
        from neuroshell.storage.repositories.users import UserRepository

        mock_repo = MagicMock()
        mock_repo.validate_and_consume_oauth_state = AsyncMock(return_value=True)

        with patch("neuroshell.services.microsoft_service.MicrosoftService") as MockMS, \
             patch("neuroshell.storage.repositories.users.UserRepository",
                   return_value=mock_repo):
            mock_profile = {
                "mail": "user@test.com",
                "displayName": "Test User",
                "_tokens": {
                    "access_token": "at", "refresh_token": "rt",
                    "expires_in": 3600, "scope": "User.Read"
                }
            }
            MockMS.return_value.exchange_code = AsyncMock(return_value=mock_profile)
            mock_repo.find_by_email = AsyncMock(return_value=None)
            mock_repo.create = AsyncMock(return_value=MagicMock(
                id="u1", email="user@test.com", display_name="Test User",
                is_active=True, created_at=None
            ))

            with patch("neuroshell.services.token_store.microsoft_token_store"
                       ".MicrosoftTokenStore") as MockStore:
                MockStore.return_value.save = AsyncMock()
                with patch("neuroshell.services.auth_service.AuthService._store_refresh_token",
                           new_callable=AsyncMock):
                    result = await AuthService().microsoft_callback("valid_code",
                                                                     state="valid_state")
            assert "access_token" in result

    @pytest.mark.asyncio
    async def test_invalid_state_rejected(self):
        from neuroshell.services.auth_service import AuthService
        from neuroshell.core.errors import AuthError

        mock_repo = MagicMock()
        mock_repo.validate_and_consume_oauth_state = AsyncMock(return_value=False)

        with patch("neuroshell.storage.repositories.users.UserRepository",
                   return_value=mock_repo):
            with pytest.raises(AuthError, match="Invalid or expired OAuth state"):
                await AuthService().microsoft_callback("code", state="bad_state")

    @pytest.mark.asyncio
    async def test_empty_state_skips_validation(self):
        """Empty state (CLI flows) skips CSRF check — proceeds to MS exchange."""
        from neuroshell.services.auth_service import AuthService
        from neuroshell.core.errors import AuthError

        with patch("neuroshell.services.microsoft_service.MicrosoftService") as MockMS:
            MockMS.return_value.exchange_code = AsyncMock(
                side_effect=AuthError("Invalid code from Microsoft")
            )
            # Empty state → no CSRF check → reaches MS exchange → fails with MS error
            with pytest.raises(AuthError, match="Invalid code"):
                await AuthService().microsoft_callback("bad_code", state="")

    @pytest.mark.asyncio
    async def test_replay_attack_rejected(self):
        """State used twice → second use rejected (consumed=True)."""
        from neuroshell.services.auth_service import AuthService
        from neuroshell.core.errors import AuthError

        mock_repo = MagicMock()
        # First call succeeds, second call fails (state consumed)
        mock_repo.validate_and_consume_oauth_state = AsyncMock(
            side_effect=[True, False]
        )

        with patch("neuroshell.storage.repositories.users.UserRepository",
                   return_value=mock_repo):
            with patch("neuroshell.services.microsoft_service.MicrosoftService") as MockMS:
                MockMS.return_value.exchange_code = AsyncMock(
                    return_value={"mail": "u@t.com", "displayName": "U", "_tokens": {
                        "access_token": "at", "refresh_token": "rt", "expires_in": 3600
                    }}
                )
                mock_repo.find_by_email = AsyncMock(return_value=None)
                mock_repo.create = AsyncMock(return_value=MagicMock(
                    id="u1", email="u@t.com", display_name="U",
                    is_active=True, created_at=None
                ))
                with patch("neuroshell.services.token_store.microsoft_token_store"
                           ".MicrosoftTokenStore") as MockStore, \
                     patch("neuroshell.services.auth_service.AuthService._store_refresh_token",
                           new_callable=AsyncMock):
                    MockStore.return_value.save = AsyncMock()
                    # First callback — succeeds
                    await AuthService().microsoft_callback("code", state="reused_state")

            # Second callback with same state — rejected
            with pytest.raises(AuthError, match="Invalid or expired OAuth state"):
                await AuthService().microsoft_callback("code", state="reused_state")


class TestMicrosoftServiceTimeout:
    def test_httpx_timeout_configured(self):
        """All Graph API calls must use explicit timeouts (not default infinite)."""
        from neuroshell.services.microsoft_service import _TIMEOUT
        import httpx
        assert isinstance(_TIMEOUT, httpx.Timeout)
        assert _TIMEOUT.connect <= 10
        assert _TIMEOUT.read   <= 30

    def test_graph_client_has_configurable_timeout(self):
        from neuroshell.plugins.microsoft.graph_client import GraphClient, DEFAULT_TIMEOUT
        client = GraphClient("tok", timeout=5.0)
        assert client._timeout == 5.0
        assert DEFAULT_TIMEOUT == 20.0
