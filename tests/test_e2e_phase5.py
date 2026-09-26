"""Offline e2e for Phase 5: shell execution is confined and guardrailed.

A guarded agent with a bound sandbox tries a deny-listed shell command; the
execution guardrail blocks it before it runs. Then an allow-listed command runs
inside the (local dev) sandbox and returns output.
"""

from __future__ import annotations

from harness.config import load_settings
from harness.environment import LocalSandboxRunner, Sandbox
from harness.fte import FTERegistry
from harness.guardrails.profiles import ExecutionRules
from harness.llm import ScriptedLLMClient
from harness.runtime import build_agent

_AGENT_YAML = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Shell", icon: "🐚", description: "runs shell in sandbox"}
intent: "Run authorised shell commands in the sandbox."
guardrails: {profile: "pentest-active"}
tools: {allow: ["bash"]}
backend: {suggested: "ollama"}
"""


def _fte(settings, root):
    d = root / "shell"
    d.mkdir(parents=True)
    (d / "agent.yaml").write_text(_AGENT_YAML, encoding="utf-8")
    (d / "system_prompt.md").write_text("# shell\n", encoding="utf-8")
    return FTERegistry.discover(settings, ftes_dir=root).get("shell")


def test_denied_shell_command_blocked_in_loop(tmp_path):
    settings = load_settings()
    fte = _fte(settings, tmp_path / "ftes")
    ws = tmp_path / "ws"
    ws.mkdir()

    # Sandbox uses the pentest-active shell rules (rm is deny-listed).
    rules = settings.guardrail_profiles["pentest-active"].execution
    sandbox = Sandbox(rules, LocalSandboxRunner())

    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "bash", "args": {"command": "rm -rf importantdir"}}',
            "FINAL: could not run that",
        ]
    )
    runnable = build_agent(fte, llm, settings, workspace=ws, sandbox=sandbox)
    result = runnable.run("delete importantdir")
    assert "blocked by execution guardrail" in result.tool_calls[0].observation
    assert "deny-listed" in result.tool_calls[0].observation


def test_allowed_shell_command_runs_in_sandbox(tmp_path):
    settings = load_settings()
    fte = _fte(settings, tmp_path / "ftes")
    ws = tmp_path / "ws"
    ws.mkdir()

    # Custom rules allowing a portable command for the success path.
    rules = ExecutionRules(sandbox_required=True, shell_allowlist=["echo"], shell_denylist=["rm"])
    sandbox = Sandbox(rules, LocalSandboxRunner())

    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "bash", "args": {"command": "echo sandbox-ran"}}',
            "FINAL: done",
        ]
    )
    runnable = build_agent(fte, llm, settings, workspace=ws, sandbox=sandbox)
    result = runnable.run("run echo")
    assert "sandbox-ran" in result.tool_calls[0].observation


def test_bash_refused_without_sandbox(tmp_path):
    settings = load_settings()
    fte = _fte(settings, tmp_path / "ftes")
    ws = tmp_path / "ws"
    ws.mkdir()
    llm = ScriptedLLMClient(
        replies=['ACTION: {"tool": "bash", "args": {"command": "echo hi"}}', "FINAL: done"]
    )
    runnable = build_agent(fte, llm, settings, workspace=ws)  # no sandbox attached
    result = runnable.run("run echo")
    assert "no sandbox" in result.tool_calls[0].observation.lower()
