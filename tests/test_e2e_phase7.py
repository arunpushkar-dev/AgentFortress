"""Offline e2e for Phase 7: a guarded agent delegates to a peer via the broker.

Recon (may_call Scanner per the shipped matrix) delegates a sub-task; the broker
runs Scanner and returns its result into Recon's context. The delegation is
audit-logged. A Reporter (may call no one) is refused.
"""

from __future__ import annotations

from harness.config import load_settings
from harness.fte import FTERegistry
from harness.llm import ScriptedLLMClient
from harness.observability.audit import AuditLedger
from harness.runtime import build_agent, build_broker

_RECON = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Recon", icon: "🐰", description: "recon"}
intent: "Recon the target."
guardrails: {profile: "read-only"}
tools: {allow: ["delegate"]}
backend: {suggested: "ollama"}
"""

_SCANNER = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Scanner", icon: "🔍", description: "scan"}
intent: "Scan authorised hosts."
guardrails: {profile: "read-only"}
tools: {allow: ["read"]}
backend: {suggested: "ollama"}
"""


def _mk(root, folder, yaml):
    d = root / folder
    d.mkdir(parents=True)
    (d / "agent.yaml").write_text(yaml, encoding="utf-8")
    (d / "system_prompt.md").write_text(f"# {folder}\n", encoding="utf-8")


def test_recon_delegates_to_scanner(tmp_path):
    from harness.config import InteractionMatrix

    settings = load_settings()
    # This test brings its own agents + matrix (independent of shipped settings).
    settings.matrix = InteractionMatrix(allowed={"Recon": ["Scanner"], "Reporter": []})
    ftes_dir = tmp_path / "ftes"
    _mk(ftes_dir, "recon", _RECON)
    _mk(ftes_dir, "scanner", _SCANNER)
    registry = FTERegistry.discover(settings, ftes_dir=ftes_dir)

    ws = tmp_path / "ws"
    ws.mkdir()
    ledger = AuditLedger(tmp_path / "ledger.jsonl")

    scripts = {
        "Recon": [
            'ACTION: {"tool": "delegate", "args": {"role": "Scanner", "task": "confirm host is live"}}',
            "FINAL: recon complete; scanner confirmed",
        ],
        "Scanner": ["FINAL: host 10.0.0.5 is live (ports 22,443)"],
    }

    def llm_for(role):
        return ScriptedLLMClient(replies=list(scripts[role]))

    broker = build_broker(settings, registry, llm_for, workspace=ws, ledger=ledger)
    recon = build_agent(
        registry.by_role("Recon"),
        llm_for("Recon"),
        settings,
        workspace=ws,
        ledger=ledger,
        broker=broker,
    )
    result = recon.run("perform recon")

    # The delegate tool was allowed and returned Scanner's answer.
    assert result.tool_calls[0].tool == "delegate"
    assert result.tool_calls[0].allowed is True
    assert "is live" in result.tool_calls[0].observation

    # The delegation is on the audit ledger.
    a2a = [e for e in ledger.read() if e.get("type") == "a2a_delegation" and e["effect"] == "allow"]
    assert a2a and a2a[0]["caller"] == "Recon" and a2a[0]["callee"] == "Scanner"


def test_reporter_cannot_delegate(tmp_path):
    settings = load_settings()
    ftes_dir = tmp_path / "ftes"
    _mk(ftes_dir, "recon", _RECON)
    _mk(ftes_dir, "scanner", _SCANNER)
    registry = FTERegistry.discover(settings, ftes_dir=ftes_dir)
    ws = tmp_path / "ws"
    ws.mkdir()

    broker = build_broker(
        settings, registry, lambda r: ScriptedLLMClient(replies=["FINAL: x"]), workspace=ws
    )
    # Reporter is not even in this registry; the matrix still refuses it (default deny).
    res = broker.delegate("Reporter", "Recon", "do recon", depth=0)
    assert not res.ok
