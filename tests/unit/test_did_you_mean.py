"""Tests for Did You Mean CLI suggestions."""
from __future__ import annotations
import pytest
from neuroshell.utils.did_you_mean import suggest_command, suggest_cli_command


class TestSuggestCommand:
    def test_typo_lits_files(self):
        result = suggest_command("lits files in downloads")
        # May match "list files" or another similar action
        assert result is not None

    def test_typo_list_procsses(self):
        result = suggest_command("list procsses")
        assert result is not None

    def test_exact_match(self):
        result = suggest_command("list files")
        assert result is not None
        assert "list" in result

    def test_unknown_returns_none(self):
        result = suggest_command("xyzzy frob quux blargh zorp")
        assert result is None

    def test_email_typo(self):
        result = suggest_command("sand email to boss")
        assert result is not None
        assert "email" in result.lower()

    def test_kill_process_suggestion(self):
        result = suggest_command("kil the process")
        assert result is not None

    def test_empty_returns_none(self):
        assert suggest_command("") is None


class TestSuggestCliCommand:
    def test_typo_dcotor(self):
        matches = suggest_cli_command("dcotor")
        assert len(matches) > 0
        assert any("doctor" in m for m in matches)

    def test_partial_auth(self):
        matches = suggest_cli_command("aut loging")
        assert len(matches) > 0

    def test_unknown_returns_empty(self):
        matches = suggest_cli_command("xyzzy_zyxzyx_blargh")
        assert matches == []

    def test_history_suggestion(self):
        matches = suggest_cli_command("histroy")
        assert len(matches) > 0
        assert any("history" in m for m in matches)
