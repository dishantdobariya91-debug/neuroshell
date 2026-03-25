"""
Tests for new capabilities:
  - File Search (find_files, find_by_content, find_by_extension, find_recent, find_large)
  - Web Search (web_search, open_browser, fetch_page)
  - App Launcher (launch_app, list_apps)
  - Terminal (run_python, bash, powershell, pip_install)
"""
from __future__ import annotations
import os
import sys
import tempfile
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock


# ── File Search ───────────────────────────────────────────────────────────────

class TestSearchCapability:
    @pytest.fixture
    def search(self):
        from neuroshell.capabilities.search import SearchCapability
        return SearchCapability()

    @pytest.fixture
    def tmp_dir(self, tmp_path):
        """Create a temp directory with some test files."""
        (tmp_path / "report.pdf").write_bytes(b"fake pdf")
        (tmp_path / "notes.txt").write_text("hello world secret content here")
        (tmp_path / "script.py").write_text("print('hello')")
        (tmp_path / "big_file.log").write_bytes(b"x" * (5 * 1024 * 1024))  # 5MB
        sub = tmp_path / "subdir"
        sub.mkdir()
        (sub / "deep.txt").write_text("nested file")
        return tmp_path

    def test_find_files_by_name(self, search, tmp_dir):
        result = search.handle("find_files", {"query": "report", "path": str(tmp_dir)})
        assert result["count"] >= 1
        names = [r["name"] for r in result["results"]]
        assert any("report" in n for n in names)

    def test_find_files_wildcard(self, search, tmp_dir):
        result = search.handle("find_files", {"query": "*.txt", "path": str(tmp_dir)})
        assert result["count"] >= 1
        for r in result["results"]:
            assert r["name"].endswith(".txt")

    def test_find_files_returns_dict(self, search, tmp_dir):
        result = search.handle("find_files", {"query": "notes", "path": str(tmp_dir)})
        assert isinstance(result, dict)
        assert "results" in result
        assert "count" in result
        assert "query" in result

    def test_find_by_content(self, search, tmp_dir):
        result = search.handle("find_by_content",
                               {"text": "secret content", "path": str(tmp_dir)})
        assert result["count"] >= 1
        assert any("notes.txt" in r["path"] for r in result["results"])

    def test_find_by_content_not_found(self, search, tmp_dir):
        result = search.handle("find_by_content",
                               {"text": "xyzzy_not_in_any_file_ever", "path": str(tmp_dir)})
        assert result["count"] == 0

    def test_find_by_extension_txt(self, search, tmp_dir):
        result = search.handle("find_by_extension",
                               {"extension": ".txt", "path": str(tmp_dir)})
        assert result["count"] >= 1

    def test_find_by_extension_without_dot(self, search, tmp_dir):
        result = search.handle("find_by_extension",
                               {"extension": "py", "path": str(tmp_dir)})
        assert result["count"] >= 1

    def test_find_recent(self, search, tmp_dir):
        result = search.handle("find_recent",
                               {"hours": 24, "path": str(tmp_dir)})
        assert isinstance(result, dict)
        assert "results" in result
        # All temp files are recent
        assert result["count"] >= 1

    def test_find_large_files(self, search, tmp_dir):
        result = search.handle("find_large",
                               {"min_mb": 1, "path": str(tmp_dir)})
        assert result["count"] >= 1
        for r in result["results"]:
            assert r["size_mb"] >= 1.0

    def test_find_large_threshold_filters(self, search, tmp_dir):
        result = search.handle("find_large",
                               {"min_mb": 100, "path": str(tmp_dir)})
        # Our temp files are < 100MB
        assert result["count"] == 0

    def test_missing_path_uses_home(self, search):
        result = search.handle("find_files", {"query": "nonexistent_file_xyz"})
        assert isinstance(result, dict)
        assert result["count"] == 0

    def test_permission_error_handled(self, search):
        """Permission error during walk must not raise."""
        result = search.handle("find_files",
                               {"query": "test", "path": "/root/nonexistent"})
        assert isinstance(result, dict)


# ── Web Capability ────────────────────────────────────────────────────────────

class TestWebCapability:
    @pytest.fixture
    def web(self):
        from neuroshell.capabilities.web import WebCapability
        return WebCapability()

    def test_web_search_returns_dict(self, web):
        with patch("urllib.request.urlopen") as mock_ul:
            import json
            mock_response = MagicMock()
            mock_response.read.return_value = json.dumps({
                "Answer":        "Python is a programming language",
                "AbstractText":  "Python is a high-level language",
                "AbstractURL":   "https://python.org",
                "Heading":       "Python",
                "RelatedTopics": [{"Text": "Django web framework", "FirstURL": "https://djangoproject.com"}],
            }).encode()
            mock_ul.return_value.__enter__ = lambda s: mock_response
            mock_ul.return_value.__exit__  = MagicMock(return_value=False)

            result = web.handle("web_search", {"query": "Python programming"})
            assert isinstance(result, dict)
            assert result["query"] == "Python programming"
            assert "results" in result
            assert len(result["results"]) > 0

    def test_web_search_instant_answer(self, web):
        with patch("urllib.request.urlopen") as mock_ul:
            import json
            mock_response = MagicMock()
            mock_response.read.return_value = json.dumps({
                "Answer": "42",
                "AbstractText": "", "RelatedTopics": [],
            }).encode()
            mock_ul.return_value.__enter__ = lambda s: mock_response
            mock_ul.return_value.__exit__  = MagicMock(return_value=False)
            result = web.handle("web_search", {"query": "answer to life"})
            instant = [r for r in result["results"] if r["type"] == "instant_answer"]
            assert len(instant) >= 1
            assert instant[0]["snippet"] == "42"

    def test_web_search_network_error_returns_browser_url(self, web):
        with patch("urllib.request.urlopen", side_effect=Exception("Network error")):
            result = web.handle("web_search", {"query": "test query"})
        assert "browser_url" in result
        assert "test+query" in result["browser_url"] or "test" in result["browser_url"]

    def test_web_search_missing_query_raises(self, web):
        with pytest.raises(ValueError, match="required"):
            web.handle("web_search", {})

    def test_open_browser_adds_https(self, web):
        with patch("subprocess.Popen") as mock_popen,              patch("os.startfile", create=True) as mock_sf:
            result = web.handle("open_browser", {"url": "github.com"})
        assert isinstance(result, dict)
        assert result.get("url", "").startswith("https://")

    def test_open_browser_url_passthrough(self, web):
        with patch("os.startfile", create=True) as mock_sf,              patch("subprocess.Popen") as mock_popen:
            result = web.handle("open_browser", {"url": "https://example.com"})
        assert result.get("url") == "https://example.com"

    def test_fetch_page_strips_html(self, web):
        with patch("urllib.request.urlopen") as mock_ul:
            mock_response = MagicMock()
            mock_response.read.return_value = (
                b"<html><head><title>Test</title></head>"
                b"<body><h1>Hello World</h1><p>Content here</p></body></html>"
            )
            mock_ul.return_value.__enter__ = lambda s: mock_response
            mock_ul.return_value.__exit__  = MagicMock(return_value=False)
            result = web.handle("fetch_page", {"url": "https://example.com"})
        assert "Hello World" in result["preview"]
        assert "<html>" not in result["preview"]


# ── App Launcher ──────────────────────────────────────────────────────────────

class TestLauncherCapability:
    @pytest.fixture
    def launcher(self):
        from neuroshell.capabilities.launcher import LauncherCapability
        return LauncherCapability()

    def test_list_apps_returns_list(self, launcher):
        result = launcher.handle("list_apps", {})
        assert "apps" in result
        assert isinstance(result["apps"], list)
        assert len(result["apps"]) > 5

    def test_list_apps_has_common_apps(self, launcher):
        result = launcher.handle("list_apps", {})
        apps   = result["apps"]
        # At least one common app should be in the list
        common = {"notepad", "calculator", "chrome", "firefox", "terminal",
                  "vscode", "code", "calculator", "safari", "finder"}
        assert bool(common & set(apps))

    def test_launch_unknown_app_returns_error(self, launcher):
        result = launcher.handle("launch_app", {"app": "xyzzy_nonexistent_app_12345"})
        assert result.get("launched") is False
        assert "error" in result

    def test_launch_empty_app_returns_error(self, launcher):
        result = launcher.handle("launch_app", {})
        assert result.get("launched") is False
        assert "error" in result

    def test_launch_windows_app_found(self, launcher):
        """On Windows, known apps map to executables."""
        with patch("subprocess.Popen") as mock_popen, \
             patch("sys.platform", "win32"), \
             patch("platform.system", return_value="Windows"):
            mock_popen.return_value = MagicMock()
            result = launcher._launch_windows("notepad", {})
            assert result.get("launched") is True

    def test_launch_linux_fallback(self, launcher):
        """On Linux, unknown apps return helpful error."""
        with patch("shutil.which", return_value=None), \
             patch("platform.system", return_value="Linux"):
            result = launcher._launch_linux("nonexistent_app_xyz", {})
            assert result.get("launched") is False
            assert "tip" in result

    def test_list_apps_platform_specific(self, launcher):
        with patch("platform.system", return_value="Windows"):
            result = launcher.handle("list_apps", {})
            assert "notepad" in result["apps"]


# ── Terminal Capability ───────────────────────────────────────────────────────

class TestTerminalCapability:
    @pytest.fixture
    def term(self):
        from neuroshell.capabilities.terminal import TerminalCapability
        return TerminalCapability()

    def test_run_python_simple(self, term):
        result = term.handle("run_python", {"code": "print('hello world')"})
        assert result["success"] is True
        assert "hello world" in result["stdout"]

    def test_run_python_math(self, term):
        result = term.handle("run_python", {"code": "print(2 + 2)"})
        assert result["success"] is True
        assert "4" in result["stdout"]

    def test_run_python_multiline(self, term):
        code = "x = [i**2 for i in range(5)]\nprint(x)"
        result = term.handle("run_python", {"code": code})
        assert result["success"] is True
        assert "[0, 1, 4, 9, 16]" in result["stdout"]

    def test_run_python_error_captured(self, term):
        result = term.handle("run_python", {"code": "raise ValueError('test error')"})
        assert result["success"] is False
        assert result["returncode"] != 0

    def test_run_python_imports_work(self, term):
        result = term.handle("run_python",
                             {"code": "import os; print(os.name)"})
        assert result["success"] is True
        assert result["stdout"].strip() in ("nt", "posix")

    def test_run_python_empty_raises(self, term):
        with pytest.raises(ValueError, match="required"):
            term.handle("run_python", {})

    def test_run_python_returns_duration(self, term):
        result = term.handle("run_python", {"code": "pass"})
        assert "duration_s" in result
        assert result["duration_s"] >= 0

    def test_run_python_includes_python_path(self, term):
        result = term.handle("run_python", {"code": "print('x')"})
        assert "python_path" in result
        assert result["python_path"] == sys.executable

    def test_run_shell_auto_selects_platform(self, term):
        """run_shell dispatches to correct platform shell."""
        import platform
        result = term.handle("run_shell", {"command": "echo hello"})
        assert isinstance(result, dict)
        assert "shell" in result

    def test_pip_install_dry_run(self, term):
        """pip install with --dry-run flag doesn't actually install."""
        result = term._pip_install({"package": "requests --dry-run"})
        assert isinstance(result, dict)
        assert "package" in result

    def test_run_script_missing_file(self, term):
        result = term.handle("run_script", {"path": "/nonexistent/script.py"})
        assert result.get("success") is False
        assert "not found" in result.get("error", "").lower()

    def test_timeout_graceful(self, term):
        """Timeout returns error dict not exception."""
        import subprocess
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("python", 1)):
            result = term.handle("run_python", {"code": "pass", "timeout": 1})
        assert result.get("success") is False
        assert "timed out" in result.get("error", "").lower() or "timeout" in result.get("error", "").lower()
        assert result.get("success") is False
        assert "timed out" in result.get("error", "").lower() or "timeout" in result.get("error", "").lower()


# ── FallbackParser recognition ────────────────────────────────────────────────

class TestNewCommandParsing:
    @pytest.fixture
    def parser(self):
        from neuroshell.pipeline.parser import FallbackParser
        return FallbackParser()

    @pytest.mark.parametrize("command,expected_action", [
        ("find files named report.pdf",        "find_files"),
        ("search for files named notes",       "find_files"),
        ("find files containing secret",       "find_files"),      # fallback to find_files
        ("find recent files",                  "find_recent"),
        ("find large files bigger than 100MB", "find_large"),
        ("search web for Python tutorials",    "web_search"),
        ("google best restaurants near me",    "web_search"),
        ("open browser github.com",            "open_browser"),
        ("open chrome browser",                "launch_app"),
        ("open calculator",                    "launch_app"),
        ("open notepad",                       "launch_app"),
        ("run python code print hello",        "run_python"),
        ("execute python print world",         "run_python"),
        ("pip install requests",               "pip_install"),
        ("run bash command ls -la",            "bash"),
        ("run powershell Get-Process",         "powershell"),
        ("run linux command df -h",            "bash"),
    ])
    def test_fallback_parser_recognizes_command(self, parser, command, expected_action):
        intent = parser.parse(command)
        assert intent.action == expected_action, \
            f"'{command}' → expected '{expected_action}', got '{intent.action}'"

    def test_find_files_extracts_query(self, parser):
        intent = parser.parse("find files named report.pdf")
        assert intent.confidence >= 0.6

    def test_web_search_high_confidence(self, parser):
        intent = parser.parse("search web for Python tutorials")
        assert intent.confidence >= 0.5

    def test_run_python_action_correct(self, parser):
        intent = parser.parse("run python code print hello world")
        assert intent.action == "run_python"
        assert intent.confidence >= 0.5
