"""Offline e2e for Phase 8: a full run is traced, metered and audit-logged."""

from __future__ import annotations

from harness.config import load_settings
from harness.fte import FTERegistry
from harness.llm import ScriptedLLMClient
from harness.observability import SessionObserver, Tracer
from harness.observability.audit import AuditLedger
from harness.observability.metrics import Metrics
from harness.runtime import build_agent

_AGENT = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Worker", icon: "🛠", description: "works"}
intent: "Do work with tools."
guardrails: {profile: "read-only"}
tools: {allow: ["read", "list"]}
backend: {suggested: "ollama"}
"""


def test_run_is_observed_and_audited(tmp_path):
    settings = load_settings()
    ftes_dir = tmp_path / "ftes"
    (ftes_dir / "worker").mkdir(parents=True)
    (ftes_dir / "worker" / "agent.yaml").write_text(_AGENT, encoding="utf-8")
    (ftes_dir / "worker" / "system_prompt.md").write_text("# worker\n", encoding="utf-8")
    fte = FTERegistry.discover(settings, ftes_dir=ftes_dir).get("worker")

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.txt").write_text("hello", encoding="utf-8")

    ledger = AuditLedger(tmp_path / "ledger.jsonl")
    observer = SessionObserver(
        tracer=Tracer("trace-1"), metrics=Metrics(), ledger=ledger, actor="Worker"
    )

    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "list", "args": {"path": "."}}',
            'ACTION: {"tool": "read", "args": {"path": "a.txt"}}',
            "FINAL: read the file",
        ]
    )
    runnable = build_agent(fte, llm, settings, workspace=ws, ledger=ledger, observer=observer)
    result = runnable.run("read a.txt")

    assert result.final == "read the file"
    summary = observer.summary()
    assert summary["model_calls"] == 3
    assert summary["tool_calls"] == 2
    assert summary["trace_id"] == "trace-1"

    # The trace persists and the ledger holds both guardrail + observability events.
    trace_path = observer.tracer.save(tmp_path / "traces")
    assert trace_path.exists()
    events = ledger.read()
    assert any(e["type"] == "model_call" for e in events)
    assert any(e["type"] == "tool_call" for e in events)
    assert any(e["type"] == "guardrail_decision" for e in events)
