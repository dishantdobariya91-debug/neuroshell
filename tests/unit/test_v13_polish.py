"""V13 polish tests — secrets, retry, templates, CLI UX, verification."""
from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestSecretMasking:
    def test_mask_hides_most_chars(self):
        from neuroshell.utils.secrets import mask
        assert mask("sk-ant-api-key-xyz") == "sk-a****"

    def test_mask_short_value(self):
        from neuroshell.utils.secrets import mask
        assert mask("ab") == "****"

    def test_mask_dict_hides_secrets(self):
        from neuroshell.utils.secrets import mask_dict
        result = mask_dict({"password": "super_secret", "username": "admin"})
        assert "super_secret" not in result["password"]
        assert result["username"] == "admin"

    def test_mask_dict_hides_token(self):
        from neuroshell.utils.secrets import mask_dict
        result = mask_dict({"access_token": "eyJhbGci...", "action": "send_email"})
        assert "eyJhbGci" not in result.get("access_token", "")

    def test_mask_dict_nested(self):
        from neuroshell.utils.secrets import mask_dict
        result = mask_dict({"config": {"api_key": "12345678", "host": "smtp.gmail.com"}})
        assert "12345678" not in result["config"]["api_key"]
        assert result["config"]["host"] == "smtp.gmail.com"

    def test_safe_log_value_secret(self):
        from neuroshell.utils.secrets import safe_log_value
        v = safe_log_value("smtp_password", "mypassword123")
        assert "mypassword123" not in v

    def test_safe_log_value_non_secret(self):
        from neuroshell.utils.secrets import safe_log_value
        v = safe_log_value("action", "send_email")
        assert v == "send_email"

    def test_no_secrets_in_secret_keys_set(self):
        from neuroshell.utils.secrets import _SECRET_KEYS
        assert "password"     in _SECRET_KEYS
        assert "access_token" in _SECRET_KEYS
        assert "api_key"      in _SECRET_KEYS


class TestRetryLogic:
    def test_retry_sync_succeeds_on_second_attempt(self):
        from neuroshell.utils.retry import retry_sync
        calls = [0]

        @retry_sync(max_attempts=2, delay=0)
        def flaky():
            calls[0] += 1
            if calls[0] < 2:
                raise ConnectionError("timeout")
            return "ok"

        assert flaky() == "ok"
        assert calls[0] == 2

    def test_retry_sync_raises_after_all_attempts(self):
        from neuroshell.utils.retry import retry_sync

        @retry_sync(max_attempts=2, delay=0)
        def always_fail():
            raise ConnectionError("always fails")

        with pytest.raises(ConnectionError):
            always_fail()

    @pytest.mark.asyncio
    async def test_retry_async_succeeds_on_retry(self):
        from neuroshell.utils.retry import retry_async
        calls = [0]

        @retry_async(max_attempts=2, delay=0)
        async def flaky():
            calls[0] += 1
            if calls[0] < 2:
                raise TimeoutError("timeout")
            return "ok"

        assert await flaky() == "ok"
        assert calls[0] == 2

    @pytest.mark.asyncio
    async def test_with_token_refresh_retries_on_401(self):
        from neuroshell.utils.retry import with_token_refresh
        calls = [0]

        async def execute(token):
            calls[0] += 1
            if calls[0] == 1:
                r = MagicMock(); r.error = "401 not connected"
                return r
            r = MagicMock(); r.error = ""
            return r

        async def refresh():
            return "new_token"

        result = await with_token_refresh(execute, refresh, "u1", max_retries=1)
        assert calls[0] == 2   # called twice (original + retry)


class TestDeterministicTemplates:
    def test_send_email_matches(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("send email to boss@company.com subject Update")
        assert r is not None
        assert r.action == "send_email"
        assert r.confidence == 1.0

    def test_email_params_extracted(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("send email to alice@test.com subject Hello body Hi there!")
        assert r.parameters.get("to") == "alice@test.com"
        assert r.parameters.get("subject") == "Hello"
        assert r.parameters.get("body") == "Hi there!"

    def test_show_files_matches(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("show files in downloads")
        assert r is not None
        assert r.action == "list_directory"

    def test_list_processes_matches(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("list running processes")
        assert r is not None
        assert r.action == "list_processes"

    def test_web_search_matches_and_extracts_query(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("search web for Python tutorials")
        assert r is not None
        assert r.action == "web_search"
        assert "Python tutorials" in r.parameters.get("query", "")

    def test_run_python_matches(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("run python code print('hello')")
        assert r is not None
        assert r.action == "run_python"
        assert "print" in r.parameters.get("code", "")

    def test_pip_install_matches(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("pip install requests")
        assert r is not None
        assert r.action == "pip_install"
        assert r.parameters.get("package") == "requests"

    def test_unknown_returns_none(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("xyzzy frob blargh 12345")
        assert r is None

    def test_template_used_in_fallback_parser(self):
        """FallbackParser should use template match for known commands."""
        from neuroshell.pipeline.parser import FallbackParser
        intent = FallbackParser().parse("send email to test@test.com subject Hi")
        assert intent.action == "send_email"
        assert intent.confidence >= 0.6   # template or rule-based match

    def test_reminder_template(self):
        from neuroshell.pipeline.templates import match_template
        r = match_template("remind me tomorrow at 9am to review PR")
        assert r is not None
        assert r.action == "schedule_task"


class TestSSHHostAllowlist:
    def test_empty_allowlist_permits_all(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent, load_allowed_hosts
        with patch.dict("os.environ", {"SSH_ALLOWED_HOSTS": ""}, clear=False):
            hosts = load_allowed_hosts()
        assert len(hosts) == 0   # empty = allow all

    def test_allowlist_blocks_unlisted_host(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent
        with patch.dict("os.environ", {"SSH_ALLOWED_HOSTS": "prod-web-01"}, clear=False):
            agent  = SSHAgent("evil-host.com", "user", password="pass")
            result = agent.run("systemctl status nginx")
        assert result.success is False
        assert "not in SSH_ALLOWED_HOSTS" in result.stderr

    @pytest.mark.skipif(True, reason="paramiko optional dep - install with pip install neuroshell[direct]")
    def test_allowlist_permits_listed_host(self):
        from neuroshell.direct.servers.ssh_agent import SSHAgent
        with patch.dict("os.environ", {"SSH_ALLOWED_HOSTS": "prod-web-01"}, clear=False), \
             patch("paramiko.SSHClient") as mock_ssh:
            mock_client = MagicMock()
            mock_ssh.return_value.__enter__ = lambda s: mock_client
            mock_client.exec_command.return_value = (
                MagicMock(), MagicMock(read=lambda: b"active\n",
                                       channel=MagicMock(recv_exit_status=lambda: 0)),
                MagicMock(read=lambda: b"")
            )
            agent = SSHAgent("prod-web-01", "user", password="pass")
            safety = agent._check_safety("systemctl status nginx")
        assert safety["allowed"] is True   # safety check passes


class TestBrowserVerification:
    def test_verify_page_function_exists(self):
        from neuroshell.direct.browser.agent import verify_page
        assert callable(verify_page)

    @pytest.mark.asyncio
    async def test_verify_page_text_match(self):
        from neuroshell.direct.browser.agent import verify_page
        mock_agent = MagicMock()
        mock_agent.get_text = AsyncMock(return_value="Application submitted successfully!")
        mock_agent._page = MagicMock()
        mock_agent._page.url = "https://uscis.gov/thank-you"

        result = await verify_page(mock_agent, expected_text="submitted successfully",
                                    expected_url_contains="thank-you")
        assert result["verified"]    is True
        assert result["text_match"]  is True
        assert result["url_match"]   is True

    @pytest.mark.asyncio
    async def test_verify_page_failure(self):
        from neuroshell.direct.browser.agent import verify_page
        mock_agent = MagicMock()
        mock_agent.get_text = AsyncMock(return_value="Error occurred")
        mock_agent._page = MagicMock()
        mock_agent._page.url = "https://example.com/error"

        result = await verify_page(mock_agent, expected_text="success")
        assert result["verified"]   is False
        assert result["text_match"] is False


class TestStartupBootstrap:
    @pytest.mark.asyncio
    async def test_startup_warns_about_default_secret(self):
        from neuroshell.startup import bootstrap_platform
        with patch("neuroshell.connectors.registry.bootstrap"), \
             patch("neuroshell.connectors.registry.list_names", return_value=[]), \
             patch("neuroshell.core.config.get_settings") as m:
            m.return_value.anthropic_api_key      = "real-key"
            m.return_value.neuroshell_secret_key  = "changeme-default-key"
            status = await bootstrap_platform()
        assert any("SECRET_KEY" in w or "default" in w.lower()
                   for w in status["warnings"])

    @pytest.mark.asyncio
    async def test_startup_warns_about_missing_api_key(self):
        from neuroshell.startup import bootstrap_platform
        with patch("neuroshell.connectors.registry.bootstrap"), \
             patch("neuroshell.connectors.registry.list_names", return_value=[]), \
             patch("neuroshell.core.config.get_settings") as m:
            m.return_value.anthropic_api_key     = ""
            m.return_value.neuroshell_secret_key = "real-secret-key-here"
            status = await bootstrap_platform()
        assert any("ANTHROPIC" in w for w in status["warnings"])
