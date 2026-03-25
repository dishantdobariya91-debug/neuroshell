"""Tests for Connect/Direct architecture — router, connectors, policy, audit."""
from __future__ import annotations
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from neuroshell.connectors.base import BaseConnector, ConnectorContext, ConnectorResult
from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode, RouteDecision


# ── ConnectorResult / ConnectorContext ─────────────────────────────────────────

class TestConnectorResult:
    def test_success_result(self):
        r = ConnectorResult(success=True, action="send_email", connector="gmail",
                            data={"sent": True})
        assert r.success is True
        assert r.connector == "gmail"

    def test_error_result(self):
        r = ConnectorResult(success=False, action="send_email", connector="gmail",
                            error="SMTP not configured")
        assert r.success is False
        assert "SMTP" in r.error

    def test_has_executed_at(self):
        r = ConnectorResult(success=True, action="x", connector="y")
        assert r.executed_at is not None


class TestConnectorContext:
    def test_defaults(self):
        ctx = ConnectorContext(user_id="u1")
        assert ctx.access_token == ""
        assert ctx.dry_run is False

    def test_with_token(self):
        ctx = ConnectorContext(user_id="u1", access_token="tok123")
        assert ctx.access_token == "tok123"


# ── Execution Router ───────────────────────────────────────────────────────────

class TestExecutionRouter:
    def _make_plan(self, action: str, capability: str = "filesystem",
                   risk: str = "low"):
        from neuroshell.core.enums import ActionCategory, RiskLevel, ExecutionClass
        from neuroshell.core.models import ExecutionPlan, ParsedIntent
        intent = ParsedIntent(
            raw_input=action, action=action,
            category=ActionCategory.FILESYSTEM,
            parameters={}, confidence=0.9,
            natural_language_summary=action,
        )
        plan = MagicMock()
        plan.intent     = intent
        plan.capability = capability
        plan.method     = action
        plan.args       = {}
        plan.risk_level = RiskLevel(risk)
        plan.id         = "test-plan-id"
        return plan

    def test_routes_to_connect_when_connector_found(self):
        router = ExecutionRouter()
        mock_connector = MagicMock()
        mock_connector.name         = "gmail"
        mock_connector.display_name = "Gmail"
        mock_connector.supports.return_value = True
        with patch("neuroshell.connectors.registry.find_for_action",
                   return_value=mock_connector):
            plan     = self._make_plan("send_email")
            decision = router.route(plan)
        assert decision.mode == ExecutionMode.CONNECT
        assert decision.connector == "gmail"

    def test_routes_to_direct_when_no_connector(self):
        router = ExecutionRouter()
        with patch("neuroshell.connectors.registry.find_for_action",
                   return_value=None):
            plan     = self._make_plan("list_directory", "filesystem")
            decision = router.route(plan)
        assert decision.mode == ExecutionMode.DIRECT

    def test_direct_allowed_for_local_capabilities(self):
        router = ExecutionRouter()
        plan   = self._make_plan("list_directory", "filesystem")
        assert router._direct_allowed(plan) is True

    def test_route_includes_reason(self):
        router = ExecutionRouter()
        with patch("neuroshell.connectors.registry.find_for_action",
                   return_value=None):
            plan     = self._make_plan("list_directory", "filesystem")
            decision = router.route(plan)
        assert len(decision.reason) > 0

    def test_dry_run_flag_propagated(self):
        router = ExecutionRouter()
        with patch("neuroshell.connectors.registry.find_for_action",
                   return_value=None):
            plan     = self._make_plan("list_directory", "filesystem")
            decision = router.route(plan, dry_run=True)
        assert decision.dry_run is True


# ── Gmail Connector ────────────────────────────────────────────────────────────

class TestGmailConnector:
    @pytest.fixture
    def connector(self):
        from neuroshell.connectors.gmail.connector import GmailConnector
        return GmailConnector()

    def test_name(self, connector):
        assert connector.name == "gmail"
        assert "send_email" in connector.supported_actions

    def test_supports_send_email(self, connector):
        assert connector.supports("send_email") is True
        assert connector.supports("unknown_action") is False

    @pytest.mark.asyncio
    async def test_dry_run_returns_ok(self, connector):
        ctx    = ConnectorContext(user_id="u1")
        result = await connector.dry_run("send_email",
                                          {"to": "a@b.com", "subject": "Test"}, ctx)
        assert result.success is True
        assert result.data.get("dry_run") is True

    @pytest.mark.asyncio
    async def test_authenticate_noop(self, connector):
        ctx = ConnectorContext(user_id="u1")
        result = await connector.authenticate(ctx)
        assert isinstance(result, ConnectorContext)

    @pytest.mark.asyncio
    async def test_execute_calls_smtp(self, connector):
        ctx = ConnectorContext(user_id="u1")
        mock_smtp = MagicMock()
        mock_smtp.is_configured.return_value = True
        mock_smtp.send_email.return_value = True
        with patch("neuroshell.services.smtp_service.SMTPEmailService",
                   return_value=mock_smtp):
            result = await connector.execute("send_email",
                {"to": "x@y.com", "subject": "Hi", "body": "Hello"}, ctx)
        assert result.success is True
        assert result.data["via"] == "smtp_gmail"

    @pytest.mark.asyncio
    async def test_execute_handles_smtp_error(self, connector):
        ctx = ConnectorContext(user_id="u1")
        mock_smtp = MagicMock()
        mock_smtp.is_configured.return_value = True
        mock_smtp.send_email.side_effect = RuntimeError("Auth failed")
        with patch("neuroshell.services.smtp_service.SMTPEmailService",
                   return_value=mock_smtp):
            result = await connector.execute("send_email",
                {"to": "x@y.com", "subject": "Hi", "body": "Hello"}, ctx)
        assert result.success is False
        assert "Auth failed" in result.error

    @pytest.mark.asyncio
    async def test_not_configured_returns_error(self, connector):
        ctx = ConnectorContext(user_id="u1")
        with patch("neuroshell.services.smtp_service.SMTPEmailService") as M:
            M.return_value.is_configured.return_value = False
            result = await connector.execute("send_email",
                {"to": "x@y.com", "subject": "Hi", "body": "Hello"}, ctx)
        assert result.success is False
        assert "not configured" in result.error.lower()


# ── Microsoft Connector ───────────────────────────────────────────────────────

class TestMicrosoftConnector:
    @pytest.fixture
    def connector(self):
        from neuroshell.connectors.microsoft.connector import MicrosoftConnector
        return MicrosoftConnector()

    def test_name(self, connector):
        assert connector.name == "microsoft"
        assert connector.requires_oauth is True

    def test_supported_actions(self, connector):
        for a in ["send_email", "create_calendar_event", "send_teams_message"]:
            assert connector.supports(a)

    @pytest.mark.asyncio
    async def test_dry_run_succeeds(self, connector):
        ctx    = ConnectorContext(user_id="u1", access_token="tok")
        result = await connector.dry_run("send_email", {"to": "a@b.com"}, ctx)
        assert result.success is True
        assert result.data.get("dry_run") is True

    @pytest.mark.asyncio
    async def test_execute_without_token_returns_error(self, connector):
        ctx    = ConnectorContext(user_id="u1")   # no token
        with patch("neuroshell.services.token_store.microsoft_token_store"
                   ".MicrosoftTokenStore.get_access_token",
                   new_callable=AsyncMock, return_value=None):
            result = await connector.execute("send_email",
                {"to": "a@b.com", "subject": "Hi"}, ctx)
        assert result.success is False
        assert "not connected" in result.error.lower()


# ── Clio Connector ────────────────────────────────────────────────────────────

class TestClioConnector:
    @pytest.fixture
    def connector(self):
        from neuroshell.connectors.clio.connector import ClioConnector
        return ClioConnector()

    def test_name(self, connector):
        assert connector.name == "clio"
        assert "clio_create_task" in connector.supported_actions

    @pytest.mark.asyncio
    async def test_dry_run_returns_preview(self, connector):
        ctx    = ConnectorContext(user_id="u1")
        result = await connector.dry_run("clio_create_task", {"name": "Review"}, ctx)
        assert result.success is True
        assert "dry_run" in result.data

    @pytest.mark.asyncio
    async def test_no_token_returns_error(self, connector):
        ctx    = ConnectorContext(user_id="u1")
        result = await connector.execute("clio_create_task", {"name": "Review"}, ctx)
        assert result.success is False


# ── Policy Layer ───────────────────────────────────────────────────────────────

class TestPolicyEngine:
    @pytest.fixture
    def policy(self):
        from neuroshell.policy.permissions import PolicyEngine
        return PolicyEngine()

    def test_low_risk_allowed(self, policy):
        from neuroshell.core.enums import RiskLevel
        d = policy.evaluate("list_directory", RiskLevel.LOW)
        assert d.allowed is True
        assert d.requires_confirmation is False

    def test_high_risk_requires_confirmation(self, policy):
        from neuroshell.core.enums import RiskLevel
        d = policy.evaluate("delete_file", RiskLevel.HIGH)
        assert d.allowed is True
        assert d.requires_confirmation is True

    def test_critical_action_blocked(self, policy):
        from neuroshell.core.enums import RiskLevel
        d = policy.evaluate("drop_database", RiskLevel.CRITICAL)
        assert d.allowed is False

    def test_domain_allowlist_blocks_unknown(self, policy):
        from neuroshell.core.enums import RiskLevel
        d = policy.evaluate("browser_action", RiskLevel.MEDIUM,
                             mode="direct", target_domain="evil-site.com")
        assert d.allowed is False

    def test_domain_allowlist_permits_known(self, policy):
        from neuroshell.core.enums import RiskLevel
        d = policy.evaluate("browser_action", RiskLevel.MEDIUM,
                             mode="direct", target_domain="uscis.gov")
        assert d.allowed is True

    def test_classify_risk_delete_high(self, policy):
        from neuroshell.policy.permissions import PolicyEngine, HIGH_RISK_ACTIONS
        from neuroshell.core.enums import RiskLevel
        r = PolicyEngine.classify_risk("delete_file")
        assert r == RiskLevel.HIGH

    def test_classify_risk_list_low(self, policy):
        from neuroshell.policy.permissions import PolicyEngine
        from neuroshell.core.enums import RiskLevel
        r = PolicyEngine.classify_risk("list_directory")
        assert r == RiskLevel.LOW


# ── Audit Logger ───────────────────────────────────────────────────────────────

class TestAuditLogger:
    def test_log_creates_record(self, tmp_path):
        from neuroshell.audit.logger import AuditLogger
        import neuroshell.audit.logger as al
        al._AUDIT_FILE = tmp_path / "audit.jsonl"
        audit  = AuditLogger()
        record = audit.log("send_email", "connect", "success",
                           user_id="u1", connector="gmail")
        assert record.action    == "send_email"
        assert record.connector == "gmail"
        assert record.mode      == "connect"
        assert len(record.record_hash) == 64   # SHA-256

    def test_record_hash_tamper_evident(self, tmp_path):
        from neuroshell.audit.logger import AuditLogger
        import neuroshell.audit.logger as al
        al._AUDIT_FILE = tmp_path / "audit.jsonl"
        audit = AuditLogger()
        r1    = audit.log("action_a", "direct", "success")
        r2    = audit.log("action_b", "direct", "success")
        assert r1.record_hash != r2.record_hash

    def test_get_recent_returns_list(self, tmp_path):
        from neuroshell.audit.logger import AuditLogger
        import neuroshell.audit.logger as al
        al._AUDIT_FILE = tmp_path / "audit.jsonl"
        audit = AuditLogger()
        for i in range(5):
            audit.log(f"action_{i}", "connect", "success")
        records = audit.get_recent(n=10)
        assert len(records) == 5

    def test_get_recent_empty_when_no_file(self, tmp_path):
        from neuroshell.audit.logger import AuditLogger
        import neuroshell.audit.logger as al
        al._AUDIT_FILE = tmp_path / "nonexistent_audit.jsonl"
        records = AuditLogger().get_recent()
        assert records == []


# ── Browser Agent ──────────────────────────────────────────────────────────────

class TestBrowserAgent:
    def test_import_succeeds(self):
        from neuroshell.direct.browser.agent import BrowserAgent, BrowserStep, BrowserResult
        assert BrowserAgent is not None

    def test_browser_result_defaults(self):
        from neuroshell.direct.browser.agent import BrowserResult
        r = BrowserResult(success=True, action="navigate")
        assert r.page_text == ""
        assert r.screenshots == []

    def test_browser_step_defaults(self):
        from neuroshell.direct.browser.agent import BrowserStep
        s = BrowserStep(action="click", target="#btn")
        assert s.timeout == 10000

    def test_fill_form_function_exists(self):
        from neuroshell.direct.browser.agent import fill_form
        assert callable(fill_form)


# ── SSH Agent ──────────────────────────────────────────────────────────────────

class TestSSHAgent:
    def test_import_succeeds(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent, SSHResult
        assert SSHAgent is not None

    def test_blocked_command_rejected(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent
        agent  = SSHAgent("host", "user", password="pass")
        result = agent.run("rm -rf /")
        assert result.success is False
        assert "blocked" in result.stderr.lower()

    def test_allowed_command_passes_safety(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent
        agent  = SSHAgent("host", "user", password="pass")
        safety = agent._check_safety("systemctl status nginx")
        assert safety["allowed"] is True

    def test_unknown_command_blocked_by_allowlist(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent
        agent  = SSHAgent("host", "user", password="pass")
        safety = agent._check_safety("xyzzy_custom_script --dangerous")
        assert safety["allowed"] is False


# ── Connector Registry ─────────────────────────────────────────────────────────

class TestConnectorRegistry:
    def test_register_and_get(self):
        from neuroshell.connectors.registry import register, get
        from neuroshell.connectors.gmail.connector import GmailConnector
        c = GmailConnector()
        register(c)
        assert get("gmail") is c

    def test_find_for_action(self):
        from neuroshell.connectors.registry import register, find_for_action
        from neuroshell.connectors.gmail.connector import GmailConnector
        register(GmailConnector())
        found = find_for_action("send_email")
        assert found is not None
        assert found.name == "gmail"

    def test_find_for_unknown_action_returns_none(self):
        from neuroshell.connectors.registry import find_for_action
        result = find_for_action("xyzzy_not_an_action_ever_12345")
        assert result is None
