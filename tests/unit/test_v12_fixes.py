"""
V12 gap-fix tests:
  - pyproject.toml build backend
  - Connector bootstrap wiring
  - Router fallback chain
  - Direct executor engine selection
  - Mode-aware routing decisions
  - SSH host safety
  - Startup platform bootstrap
  - Planner browser/SSH mappings
"""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ── Build system ───────────────────────────────────────────────────────────────

class TestBuildSystem:
    def test_build_backend_is_correct(self):
        content = open('pyproject.toml').read()
        assert 'setuptools.build_meta' in content
        assert 'setuptools.backends.legacy' not in content

    def test_optional_deps_declared(self):
        content = open('pyproject.toml').read()
        assert '[project.optional-dependencies]' in content
        assert 'playwright' in content
        assert 'paramiko' in content

    def test_no_duplicate_redis(self):
        content = open('pyproject.toml').read()
        redis_lines = [l for l in content.split('\n') if '"redis' in l]
        # Strip duplicates check
        assert len(redis_lines) == len(set(redis_lines))


# ── Startup bootstrap ─────────────────────────────────────────────────────────

class TestStartupBootstrap:
    @pytest.mark.asyncio
    async def test_bootstrap_returns_status(self):
        from neuroshell.startup import bootstrap_platform
        with patch('neuroshell.connectors.registry.bootstrap'), \
             patch('neuroshell.connectors.registry.list_names', return_value=['gmail']):
            status = await bootstrap_platform()
        assert isinstance(status, dict)
        assert 'connectors' in status
        assert 'direct_modes' in status
        assert 'warnings' in status

    @pytest.mark.asyncio
    async def test_bootstrap_survives_connector_failure(self):
        from neuroshell.startup import bootstrap_platform
        with patch('neuroshell.connectors.registry.bootstrap',
                   side_effect=RuntimeError("connector error")):
            status = await bootstrap_platform()
        assert isinstance(status, dict)
        assert len(status['warnings']) > 0

    @pytest.mark.asyncio
    async def test_local_mode_always_in_direct_modes(self):
        from neuroshell.startup import bootstrap_platform
        with patch('neuroshell.connectors.registry.bootstrap'), \
             patch('neuroshell.connectors.registry.list_names', return_value=[]):
            status = await bootstrap_platform()
        assert 'local' in status['direct_modes']

    def test_bootstrap_sync_wrapper_exists(self):
        from neuroshell.startup import bootstrap_platform_sync
        assert callable(bootstrap_platform_sync)


# ── Router fallback chain ─────────────────────────────────────────────────────

class TestRouterFallback:
    def _make_plan(self, action: str, capability: str = "microsoft",
                   risk: str = "medium"):
        from neuroshell.core.enums import RiskLevel
        p = MagicMock()
        p.intent.action = action
        p.capability    = capability
        p.method        = action
        p.args          = {"to": "a@b.com"}
        p.risk_level    = RiskLevel(risk)
        p.id            = "test-id"
        return p

    def test_connect_with_fallback_set(self):
        from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode
        mock_c = MagicMock(); mock_c.name = "gmail"; mock_c.display_name = "Gmail"
        with patch('neuroshell.connectors.registry.find_for_action', return_value=mock_c):
            d = ExecutionRouter().route(self._make_plan("send_email", "microsoft"))
        assert d.mode == ExecutionMode.CONNECT
        assert d.fallback_mode == "direct"

    def test_connect_no_fallback_when_direct_blocked(self):
        from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode
        mock_c = MagicMock(); mock_c.name = "clio"; mock_c.display_name = "Clio"
        with patch('neuroshell.connectors.registry.find_for_action', return_value=mock_c):
            d = ExecutionRouter().route(self._make_plan("clio_create_task", "clio", "critical"))
        assert d.mode == ExecutionMode.CONNECT
        # critical risk → no fallback to direct
        assert d.fallback_mode is None

    def test_decision_has_engine_field(self):
        from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode
        with patch('neuroshell.connectors.registry.find_for_action', return_value=None):
            d = ExecutionRouter().route(self._make_plan("list_directory", "filesystem", "low"))
        assert hasattr(d, 'engine')

    def test_connect_mode_metadata(self):
        from neuroshell.pipeline.router import ExecutionRouter, ExecutionMode
        mock_c = MagicMock(); mock_c.name = "microsoft"; mock_c.display_name = "Microsoft 365"
        with patch('neuroshell.connectors.registry.find_for_action', return_value=mock_c):
            d = ExecutionRouter().route(self._make_plan("send_email"))
        assert d.metadata.get('connector') == 'microsoft'
        assert 'fallback' in d.metadata

    @pytest.mark.asyncio
    async def test_connect_falls_back_on_auth_error(self):
        from neuroshell.pipeline.router import execute_connect, ExecutionMode, RouteDecision
        from neuroshell.connectors.base import ConnectorResult

        plan = self._make_plan("send_email", "microsoft")
        decision = RouteDecision(mode=ExecutionMode.CONNECT, connector="microsoft",
                                  engine="api", fallback_mode="direct",
                                  reason="test")

        mock_c = MagicMock()
        mock_c.dry_run   = AsyncMock()
        mock_c.execute   = AsyncMock(return_value=ConnectorResult(
            success=False, action="send_email", connector="microsoft",
            error="not connected — please run neuro auth microsoft"
        ))
        mock_c.verify    = AsyncMock()

        with patch('neuroshell.connectors.registry.get', return_value=mock_c), \
             patch('neuroshell.direct.executor.DirectExecutor.execute') as mock_direct:
            from neuroshell.core.enums import ExecutionStatus, Platform
            from neuroshell.core.models import ExecutionResult as ER
            mock_direct.return_value = ER(
                plan_id="x", status=ExecutionStatus.SUCCESS,
                output={"sent": True, "via": "smtp"}, platform=Platform.UNKNOWN
            )
            result = await execute_connect(plan, decision, user_id="u1")

        # Should have fallen back to Direct
        assert result.status == ExecutionStatus.SUCCESS
        assert result.metadata.get("mode") in ("direct_fallback", "connect")


# ── Direct executor ───────────────────────────────────────────────────────────

class TestDirectExecutor:
    def test_import(self):
        from neuroshell.direct.executor import DirectExecutor, DirectEngine, select_engine
        assert DirectExecutor is not None

    def test_select_engine_browser(self):
        from neuroshell.direct.executor import select_engine, DirectEngine
        assert select_engine("fill_web_form") == DirectEngine.BROWSER
        assert select_engine("browser_login") == DirectEngine.BROWSER

    def test_select_engine_ssh(self):
        from neuroshell.direct.executor import select_engine, DirectEngine
        assert select_engine("ssh_run_command") == DirectEngine.SSH
        assert select_engine("restart_remote_service") == DirectEngine.SSH

    def test_select_engine_local_default(self):
        from neuroshell.direct.executor import select_engine, DirectEngine
        assert select_engine("list_directory", "filesystem") == DirectEngine.LOCAL
        assert select_engine("run_python", "terminal")       == DirectEngine.LOCAL
        assert select_engine("web_search", "web")            == DirectEngine.LOCAL

    def test_dry_run_browser_shows_target(self):
        from neuroshell.direct.executor import DirectExecutor
        plan = MagicMock()
        plan.intent.action = "fill_web_form"
        plan.capability    = "browser"
        plan.method        = "fill_web_form"
        plan.args          = {"url": "https://uscis.gov/form"}
        plan.risk_level    = MagicMock(value="high")
        plan.execution_class = MagicMock(value="normal")
        plan.id            = "test"
        result = DirectExecutor().dry_run(plan)
        assert result.output.get("engine") == "browser"
        assert result.output.get("mode")   == "direct"

    def test_dry_run_ssh_shows_host(self):
        from neuroshell.direct.executor import DirectExecutor
        plan = MagicMock()
        plan.intent.action = "ssh_run_command"
        plan.capability    = "ssh"
        plan.method        = "ssh_run"
        plan.args          = {"host": "prod-web-01", "command": "systemctl status nginx"}
        plan.risk_level    = MagicMock(value="high")
        plan.execution_class = MagicMock(value="normal")
        plan.id            = "test"
        result = DirectExecutor().dry_run(plan)
        assert result.output.get("engine") == "ssh"
        assert result.output.get("host")   == "prod-web-01"

    def test_browser_unavailable_returns_friendly_error(self):
        from neuroshell.direct.executor import DirectExecutor
        plan = MagicMock()
        plan.intent.action   = "fill_web_form"
        plan.capability      = "browser"
        plan.method          = "fill_web_form"
        plan.args            = {"url": "https://example.com"}
        plan.risk_level      = MagicMock(value="high")
        plan.id              = "test"
        with patch("neuroshell.direct.browser.agent.BrowserAgent",
                   side_effect=ImportError("No module named 'playwright'")):
            result = DirectExecutor()._execute_browser(plan)
        assert result.status.value in ("failed", "blocked")

    def test_local_delegates_to_executor(self):
        from neuroshell.direct.executor import DirectExecutor
        from neuroshell.core.enums import ExecutionStatus, Platform
        from neuroshell.core.models import ExecutionResult as ER
        plan = MagicMock()
        plan.intent.action = "list_directory"
        plan.capability    = "filesystem"
        with patch("neuroshell.pipeline.executor.Executor.execute") as mock_exec:
            mock_exec.return_value = ER(plan_id="x", status=ExecutionStatus.SUCCESS,
                                         output={"count": 5}, platform=Platform.LINUX)
            result = DirectExecutor()._execute_local(plan)
        assert result.status == ExecutionStatus.SUCCESS


# ── Planner browser/SSH mappings ──────────────────────────────────────────────

class TestPlannerNewMappings:
    def test_fill_web_form_maps_to_browser(self):
        from neuroshell.pipeline.planner import ACTION_MAP
        assert "fill_web_form" in ACTION_MAP
        cap, method, risk = ACTION_MAP["fill_web_form"]
        assert cap == "browser"

    def test_ssh_run_command_maps_to_ssh(self):
        from neuroshell.pipeline.planner import ACTION_MAP
        assert "ssh_run_command" in ACTION_MAP
        cap, method, risk = ACTION_MAP["ssh_run_command"]
        assert cap == "ssh"

    def test_restart_remote_service_is_high_risk(self):
        from neuroshell.pipeline.planner import ACTION_MAP
        from neuroshell.core.enums import RiskLevel
        assert "restart_remote_service" in ACTION_MAP
        _, _, risk = ACTION_MAP["restart_remote_service"]
        assert risk == RiskLevel.HIGH

    def test_browser_actions_are_high_risk(self):
        from neuroshell.pipeline.planner import ACTION_MAP
        from neuroshell.core.enums import RiskLevel
        for action in ["fill_web_form", "browser_login", "portal_automation"]:
            assert action in ACTION_MAP
            _, _, risk = ACTION_MAP[action]
            assert risk == RiskLevel.HIGH


# ── Router direct policy ──────────────────────────────────────────────────────

class TestRouterDirectPolicy:
    def _make_plan(self, cap: str, risk: str = "low"):
        from neuroshell.core.enums import RiskLevel
        p = MagicMock()
        p.intent.action = "test_action"
        p.capability    = cap
        p.risk_level    = RiskLevel(risk)
        return p

    def test_local_caps_always_allowed(self):
        from neuroshell.pipeline.router import ExecutionRouter
        r = ExecutionRouter()
        for cap in ["filesystem", "process", "terminal", "search", "web"]:
            assert r._direct_allowed(self._make_plan(cap)) is True

    def test_critical_risk_blocks_direct(self):
        from neuroshell.pipeline.router import ExecutionRouter
        assert ExecutionRouter()._direct_allowed(
            self._make_plan("filesystem", "critical")) is False

    def test_high_risk_non_local_blocks_direct(self):
        from neuroshell.pipeline.router import ExecutionRouter
        # "unknown_cap" with high risk should be blocked
        assert ExecutionRouter()._direct_allowed(
            self._make_plan("unknown_cap_xyz", "high")) is False

    def test_browser_cap_allowed(self):
        from neuroshell.pipeline.router import ExecutionRouter
        assert ExecutionRouter()._direct_allowed(
            self._make_plan("browser", "high")) is True

    def test_ssh_cap_allowed(self):
        from neuroshell.pipeline.router import ExecutionRouter
        assert ExecutionRouter()._direct_allowed(
            self._make_plan("ssh", "high")) is True
