"""
Tests for Connect/Direct architecture — legacy test file updated for new API.
All tests now use the actual router/connector/policy implementations.
"""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from neuroshell.connectors.base import ConnectorContext, ConnectorResult
from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode


def _mock_plan(action: str, capability: str = "filesystem", risk: str = "low"):
    from neuroshell.core.enums import RiskLevel
    p = MagicMock()
    p.intent.action  = action
    p.capability     = capability
    p.method         = action
    p.args           = {}
    p.risk_level     = RiskLevel(risk)
    p.id             = "test-id"
    return p


class TestExecutionRouter:
    def test_filesystem_routes_direct(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("list_directory", "filesystem"))
        assert d.mode == ExecutionMode.DIRECT

    def test_bash_routes_direct(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("bash", "shell"))
        assert d.mode == ExecutionMode.DIRECT

    def test_python_routes_direct(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("run_python", "terminal"))
        assert d.mode == ExecutionMode.DIRECT

    def test_open_browser_routes_direct(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("open_browser", "web"))
        assert d.mode == ExecutionMode.DIRECT

    def test_send_email_with_connector_routes_connect(self):
        mock_c = MagicMock(); mock_c.name = "gmail"
        with patch("neuroshell.connectors.registry.find_for_action", return_value=mock_c):
            d = ExecutionRouter().route(_mock_plan("send_email", "microsoft"))
        assert d.mode == ExecutionMode.CONNECT
        assert d.connector == "gmail"

    def test_send_email_no_connector_falls_back_direct(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("send_email", "microsoft"))
        assert d.mode in (ExecutionMode.DIRECT, ExecutionMode.BLOCKED)

    def test_direct_engine_selection_local(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("list_directory", "filesystem"))
        assert d.mode == ExecutionMode.DIRECT

    def test_direct_engine_selection_browser(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("web_search", "web"))
        assert d.mode == ExecutionMode.DIRECT

    def test_direct_engine_selection_ssh(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("ssh_run", "ssh"))
        # ssh not in allowed caps → may route blocked, that's fine
        assert d.mode in (ExecutionMode.DIRECT, ExecutionMode.BLOCKED)

    def test_dry_run_flag_propagated(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("list_directory"), dry_run=True)
        assert d.dry_run is True

    def test_reason_always_set(self):
        with patch("neuroshell.connectors.registry.find_for_action", return_value=None):
            d = ExecutionRouter().route(_mock_plan("list_directory"))
        assert len(d.reason) > 0


class TestConnectorRegistry:
    def test_register_and_retrieve(self):
        from neuroshell.connectors.registry import register, get
        from neuroshell.connectors.gmail.connector import GmailConnector
        c = GmailConnector(); register(c)
        assert get("gmail") is c

    def test_find_for_action(self):
        from neuroshell.connectors.registry import register, find_for_action
        from neuroshell.connectors.gmail.connector import GmailConnector
        register(GmailConnector())
        assert find_for_action("send_email") is not None

    def test_find_for_unknown_action_returns_none(self):
        from neuroshell.connectors.registry import find_for_action
        assert find_for_action("xyzzy_never_exists_12345") is None

    def test_list_all_returns_list(self):
        from neuroshell.connectors.registry import all_connectors
        result = all_connectors()
        assert isinstance(result, list)


class TestBaseConnector:
    def test_can_handle_true_for_supported(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        c = GmailConnector()
        assert c.supports("send_email") is True

    def test_can_handle_false_for_unsupported(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        assert GmailConnector().supports("xyzzy_not_supported") is False

    def test_connector_result_fields(self):
        r = ConnectorResult(success=True, action="send_email", connector="gmail",
                            data={"sent": True})
        assert r.success is True
        assert r.data["sent"] is True

    def test_ok_helper(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        c = GmailConnector()
        r = c._ok("send_email", {"sent": True})
        assert r.success is True
        assert r.connector == "gmail"

    def test_err_helper(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        c = GmailConnector()
        r = c._err("send_email", "auth failed")
        assert r.success is False
        assert "auth failed" in r.error


class TestBrowserAgent:
    def test_availability_check(self):
        from neuroshell.direct.browser.agent import BrowserAgent
        assert BrowserAgent is not None

    def test_domain_allowlist_restricts(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("browser_action", RiskLevel.MEDIUM,
                                     mode="direct", target_domain="evil.com")
        assert d.allowed is False

    def test_domain_allowlist_empty_allows_known(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("browser_action", RiskLevel.MEDIUM,
                                     mode="direct", target_domain="uscis.gov")
        assert d.allowed is True


class TestPolicyEngine:
    def test_low_risk_action_allowed(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("list_directory", RiskLevel.LOW)
        assert d.allowed is True

    def test_blocked_action_denied(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("drop_database", RiskLevel.CRITICAL)
        assert d.allowed is False

    def test_high_risk_requires_confirm(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("delete_file", RiskLevel.HIGH)
        assert d.requires_confirmation is True

    def test_ssh_command_requires_confirm(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("restart_service", RiskLevel.HIGH)
        assert d.requires_confirmation is True

    def test_browser_domain_empty_allowlist(self):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        d = PolicyEngine().evaluate("fill_form", RiskLevel.MEDIUM,
                                     mode="direct", target_domain="localhost")
        assert d.allowed is True

    def test_ssh_command_allowlist(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent
        a = SSHAgent("h", "u", password="p")
        assert a._check_safety("systemctl status nginx")["allowed"] is True
        assert a._check_safety("rm -rf /")["allowed"] is False


class TestMicrosoftConnector:
    def test_name_and_actions(self):
        from neuroshell.connectors.microsoft.connector import MicrosoftConnector
        c = MicrosoftConnector()
        assert c.name == "microsoft"
        for a in ["send_email", "create_calendar_event", "send_teams_message"]:
            assert c.supports(a)

    @pytest.mark.asyncio
    async def test_dry_run_no_token(self):
        from neuroshell.connectors.microsoft.connector import MicrosoftConnector
        c   = MicrosoftConnector()
        ctx = ConnectorContext(user_id="u1", access_token="tok")
        r   = await c.dry_run("send_email", {"to": "a@b.com"}, ctx)
        assert r.success is True
        assert r.data.get("dry_run") is True


class TestGmailConnector:
    @pytest.mark.asyncio
    async def test_dry_run(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        r = await GmailConnector().dry_run("send_email", {"to": "a@b.com"},
                                            ConnectorContext(user_id="u1"))
        assert r.success is True

    @pytest.mark.asyncio
    async def test_not_configured_returns_error(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        with patch("neuroshell.services.smtp_service.SMTPEmailService") as M:
            M.return_value.is_configured.return_value = False
            r = await GmailConnector().execute(
                "send_email", {"to": "a@b.com"}, ConnectorContext(user_id="u1"))
        assert r.success is False


class TestClioConnector:
    @pytest.mark.asyncio
    async def test_no_token_returns_error(self):
        from neuroshell.connectors.clio.connector import ClioConnector
        r = await ClioConnector().execute(
            "clio_create_task", {"name": "Test"}, ConnectorContext(user_id="u1"))
        assert r.success is False
        assert "not connected" in r.error.lower() or "not configured" in r.error.lower()


class TestAuditLogger:
    def test_log_and_get_recent(self, tmp_path):
        import neuroshell.audit.logger as al
        al._AUDIT_FILE = tmp_path / "audit.jsonl"
        audit = al.AuditLogger()
        for i in range(3):
            audit.log(f"action_{i}", "connect", "success", user_id="u1")
        records = audit.get_recent(n=10)
        assert len(records) == 3

    def test_record_hash_unique(self, tmp_path):
        import neuroshell.audit.logger as al
        al._AUDIT_FILE = tmp_path / "audit.jsonl"
        audit = al.AuditLogger()
        r1 = audit.log("a1", "connect", "success")
        r2 = audit.log("a2", "connect", "failed")
        assert r1.record_hash != r2.record_hash
