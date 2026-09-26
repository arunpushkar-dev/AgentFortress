"""Offline e2e for Phase 6: an agent recalls memory + uses (mocked) web search.

Proves memory is wired into the guarded loop: the agent remembers a finding,
recalls it, and a mocked web_search ingests results as UNTRUSTED (quarantined).
"""

from __future__ import annotations

from harness.config import load_settings
from harness.fte import FTERegistry
from harness.llm import ScriptedLLMClient
from harness.runtime import build_agent

_AGENT_YAML = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Analyst", icon: "🧪", description: "analyses and remembers"}
intent: "Analyse findings and remember them."
guardrails: {profile: "read-only"}
tools: {allow: ["remember", "recall", "web_search"]}
backend: {suggested: "ollama"}
memory: {long_term: true, write_triggers: ["end_of_session"]}
"""


def _fte(settings, root):
    d = root / "analyst"
    d.mkdir(parents=True)
    (d / "agent.yaml").write_text(_AGENT_YAML, encoding="utf-8")
    (d / "system_prompt.md").write_text("# analyst\n", encoding="utf-8")
    return FTERegistry.discover(settings, ftes_dir=root).get("analyst")


def test_remember_recall_and_web_search(tmp_path):
    settings = load_settings()
    fte = _fte(settings, tmp_path / "ftes")
    ws = tmp_path / "ws"
    ws.mkdir()

    def fake_search(query):
        return ["ExampleCorp runs nginx 1.18 (from a scraped page)"]

    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "remember", "args": {"note": "host exposes SSH on 22", "severity": "medium"}}',
            'ACTION: {"tool": "recall", "args": {"query": "ssh port"}}',
            'ACTION: {"tool": "web_search", "args": {"query": "ExampleCorp tech stack"}}',
            "FINAL: analysis complete",
        ]
    )
    runnable = build_agent(fte, llm, settings, workspace=ws, web_search=fake_search)
    result = runnable.run("analyse the host")

    # remember -> a finding was persisted
    assert runnable.memory is not None
    assert len(runnable.memory.findings.all()) == 1
    # recall surfaced the remembered finding
    assert "SSH" in result.tool_calls[1].observation
    # web_search results were ingested as UNTRUSTED (quarantined), not retrievable
    assert runnable.memory.vectors.quarantined
    assert "nginx" in result.tool_calls[2].observation
    # end-of-session consolidation counts the findings
    assert runnable.consolidate() == 1
