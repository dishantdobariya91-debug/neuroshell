"""Tests for Microsoft Graph client retry and timeout handling."""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import httpx

from neuroshell.plugins.microsoft.graph_client import GraphClient


@pytest.fixture
def client():
    return GraphClient(access_token="test_token_xyz", timeout=5.0)


class TestHeaders:
    def test_auth_header_set(self, client):
        assert "Authorization" in client._headers
        assert client._headers["Authorization"] == "Bearer test_token_xyz"

    def test_content_type_json(self, client):
        assert client._headers["Content-Type"] == "application/json"


class TestTimeout:
    def test_timeout_configured(self, client):
        assert client._timeout == 5.0

    def test_default_timeout_is_reasonable(self):
        from neuroshell.plugins.microsoft.graph_client import DEFAULT_TIMEOUT
        assert 10 <= DEFAULT_TIMEOUT <= 60


class TestRetryConfig:
    def test_max_retries_defined(self):
        from neuroshell.plugins.microsoft.graph_client import MAX_RETRIES
        assert MAX_RETRIES >= 2

    def test_retry_delays_defined(self):
        from neuroshell.plugins.microsoft.graph_client import RETRY_DELAYS
        assert len(RETRY_DELAYS) >= 2
        assert all(d > 0 for d in RETRY_DELAYS)

    def test_retry_delays_increase(self):
        from neuroshell.plugins.microsoft.graph_client import RETRY_DELAYS
        for i in range(len(RETRY_DELAYS) - 1):
            assert RETRY_DELAYS[i] < RETRY_DELAYS[i + 1]


class TestGetList:
    @pytest.mark.asyncio
    async def test_get_list_returns_list(self, client):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"value": [{"id": "1"}, {"id": "2"}]}
        mock_resp.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient") as MockClient:
            mock_instance = AsyncMock()
            mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
            mock_instance.__aexit__ = AsyncMock(return_value=False)
            mock_instance.get = AsyncMock(return_value=mock_resp)
            MockClient.return_value = mock_instance

            result = await client.get_list("/me/events")

        assert isinstance(result, list)
