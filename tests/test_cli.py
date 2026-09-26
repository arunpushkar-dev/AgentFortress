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


# --- Phase 1: setup wizard + registry-backed list --------------------------- #


def test_setup_persists_backend_choice(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    result = runner.invoke(
        app, ["setup", "_template", "--backend", "ollama", "--model", "llama3.1:8b"]
    )
    assert result.exit_code == 0
    assert "Setup complete" in result.stdout
    assert (tmp_path / "_template.json").exists()


def test_setup_rejects_unknown_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    result = runner.invoke(app, ["setup", "_template", "--backend", "nope"])
    assert result.exit_code == 1
    assert "Unknown backend" in result.stdout


def test_list_shows_configured_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    runner.invoke(app, ["setup", "_template", "--backend", "ollama", "--model", "m1"])
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 0
    assert "ollama:m1" in result.stdout


def test_chat_requires_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))  # empty -> not configured
    result = runner.invoke(app, ["chat", "_template"])
    assert result.exit_code == 1
    assert "setup" in result.stdout
