"""Tests for the Microsoft capability handler."""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from neuroshell.capabilities.microsoft import MicrosoftCapability

@pytest.fixture
def cap():
    return MicrosoftCapability()

class TestTokenRetrieval:
    def test_explicit_token_used_directly(self, cap):
        assert cap._require_token({"access_token": "explicit"}) == "explicit"

    def test_no_token_raises_permission_error(self, cap):
        with pytest.raises(PermissionError, match="Microsoft authentication required"):
            cap._require_token({})

class TestDispatch:
    def test_unknown_method_raises(self, cap):
        with pytest.raises(ValueError, match="Unknown Microsoft method"):
            cap.handle("nonexistent", {})

    def test_generic_returns_dict(self, cap):
        result = cap._generic({"test": "v"})
        assert isinstance(result, dict)

class TestSendEmail:
    @pytest.mark.asyncio
    async def test_requires_to_field(self, cap):
        with pytest.raises(ValueError, match="'to' address is required"):
            await cap._async_send_email("tok", {"subject": "S"})

    @pytest.mark.asyncio
    async def test_calls_graph_service(self, cap):
        # MicrosoftService is imported inside the method — patch at module level
        with patch("neuroshell.services.microsoft_service.MicrosoftService") as M:
            M.return_value.send_email = AsyncMock(return_value=True)
            result = await cap._async_send_email("tok",
                {"to": "a@b.com", "subject": "Hi", "body": "Hey"})
        assert result["sent"] is True

    @pytest.mark.asyncio
    async def test_returns_sent_false_on_failure(self, cap):
        with patch("neuroshell.services.microsoft_service.MicrosoftService") as M:
            M.return_value.send_email = AsyncMock(return_value=False)
            result = await cap._async_send_email("tok",
                {"to": "a@b.com", "subject": "S", "body": "B"})
        assert result["sent"] is False

class TestListEvents:
    @pytest.mark.asyncio
    async def test_returns_count(self, cap):
        events = [{"id": "1"}, {"id": "2"}]
        with patch("neuroshell.services.microsoft_service.MicrosoftService") as M:
            M.return_value.list_calendar_events = AsyncMock(return_value=events)
            result = await cap._async_list_events("tok", {})
        assert result["count"] == 2

class TestExecutorRegistration:
    def test_microsoft_registered(self):
        from neuroshell.pipeline.executor import Executor
        assert "microsoft" in Executor()._capability_handlers

    def test_microsoft_handler_callable(self):
        from neuroshell.pipeline.executor import Executor
        assert callable(Executor()._capability_handlers["microsoft"])
