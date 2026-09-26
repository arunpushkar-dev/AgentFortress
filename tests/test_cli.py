"""CLI smoke tests (Phase 0). Exercise every command via Typer's CliRunner.

No network or API keys are touched.
"""

from __future__ import annotations

from typer.testing import CliRunner

from harness.cli import app

runner = CliRunner()


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "AgentFortress" in result.stdout


def test_backends_lists_catalog():
    result = runner.invoke(app, ["backends"])
    assert result.exit_code == 0
    assert "ollama" in result.stdout
    assert "openai" in result.stdout
    assert "kimi" in result.stdout


def test_list_finds_template():
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0
    # The _template folder ships an agent.yaml with role "Template".
    assert "Template" in result.stdout


def test_configure_reports_valid():
    result = runner.invoke(app, ["configure"])
    assert result.exit_code == 0
    assert "Configuration is valid." in result.stdout
    assert "Interaction matrix" in result.stdout


def test_chat_unknown_fte_fails_closed():
    result = runner.invoke(app, ["chat", "does-not-exist"])
    assert result.exit_code == 1


def test_chat_known_fte_resolves():
    result = runner.invoke(app, ["chat", "_template"])
    assert result.exit_code == 0
    assert "Phase 1" in result.stdout
