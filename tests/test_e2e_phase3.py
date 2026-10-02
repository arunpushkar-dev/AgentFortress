"""Offline end-to-end test for Phase 3 (Guardrail engine).

Runs a real guarded ReAct agent (built by harness.runtime.build_agent) against a
scripted model that tries to use a tool it was NOT granted. Proves the DoD:
the denied tool never executes AND the denial is written to the audit ledger.
"""

from __future__ import annotations

from pathlib import Path

from harness.config import load_settings
from harness.fte import FTERegistry
from harness.llm import ScriptedLLMClient
from harness.observability.audit import AuditLedger
from harness.runtime import build_agent

_AGENT_YAML = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Locked", icon: "🔒", description: "read-only probe"}
intent: "Only read; never write."
guardrails: {profile: "read-only"}
tools: {allow: ["read", "list"]}
backend: {suggested: "ollama"}
"""


def _make_fte(root: Path):
    d = root / "locked"
    d.mkdir()
    (d / "agent.yaml").write_text(_AGENT_YAML, encoding="utf-8")
    (d / "system_prompt.md").write_text("# You only read.\n", encoding="utf-8")
    return d


def test_denied_tool_never_runs_and_is_audited(tmp_path):
    settings = load_settings()
    ftes_dir = tmp_path / "ftes"
    ftes_dir.mkdir()
    _make_fte(ftes_dir)
    fte = FTERegistry.discover(settings, ftes_dir=ftes_dir).get("locked")

    workspace = tmp_path / "ws"
    workspace.mkdir()
    ledger = AuditLedger(tmp_path / "ledger.jsonl")

    # Model tries to WRITE (not granted -> least-agency deny), then finalises.
    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "write", "args": {"path": "pwned.txt", "content": "x"}}',
            "FINAL: I was not allowed to write.",
        ]
    )
    runnable = build_agent(fte, llm, settings, workspace=workspace, ledger=ledger)
    result = runnable.run("please create pwned.txt")

    # The denied tool never executed.
    assert result.tool_calls[0].allowed is False
    assert not (workspace / "pwned.txt").exists()

    # And the denial is on the immutable ledger.
    denials = [
        e
        for e in ledger.read()
        if e.get("type") == "guardrail_decision" and e["decision"]["effect"] == "deny"
    ]
    assert denials and denials[0]["action"]["tool"] == "write"
    assert denials[0]["actor"] == "Locked"
