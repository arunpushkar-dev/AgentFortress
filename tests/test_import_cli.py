"""Agent import CLI tests - Phase 11."""

from __future__ import annotations

from typer.testing import CliRunner

from harness.cli import app

runner = CliRunner()

_GOOD = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Imported", icon: "📦", description: "an imported agent"}
intent: "Do imported work."
guardrails: {profile: "read-only"}
tools: {allow: ["read"]}
backend: {suggested: "ollama"}
"""


def _make_src(tmp_path):
    d = tmp_path / "src_fte"
    d.mkdir()
    (d / "agent.yaml").write_text(_GOOD, encoding="utf-8")
    (d / "system_prompt.md").write_text("# imported\n", encoding="utf-8")
    return d


def test_fte_validate_ok(tmp_path):
    src = _make_src(tmp_path)
    result = runner.invoke(app, ["fte", "validate", str(src)])
    assert result.exit_code == 0
    assert "Valid FTE" in result.stdout and "Imported" in result.stdout


def test_fte_validate_rejects_bad_apiversion(tmp_path):
    src = _make_src(tmp_path)
    (src / "agent.yaml").write_text(
        _GOOD.replace("agentfortress/v1", "agentfortress/v9"), encoding="utf-8"
    )
    result = runner.invoke(app, ["fte", "validate", str(src)])
    assert result.exit_code == 1
    assert "Invalid FTE" in result.stdout


def test_fte_import_copies_into_ftes(tmp_path, monkeypatch):
    # Import into an isolated ftes/ dir by patching the repo root used by the CLI.
    import harness.config as config

    fake_root = tmp_path / "fortress"
    (fake_root / "ftes").mkdir(parents=True)
    monkeypatch.setattr(config, "REPO_ROOT", fake_root)

    src = _make_src(tmp_path)
    result = runner.invoke(app, ["fte", "import", str(src), "--name", "imported_fte"])
    assert result.exit_code == 0
    assert (fake_root / "ftes" / "imported_fte" / "agent.yaml").exists()
