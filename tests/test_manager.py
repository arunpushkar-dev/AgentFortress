"""The built-in Manager orchestrator - tests. Offline."""

from __future__ import annotations

from harness.config import load_settings
from harness.fte import FTERegistry
from harness.fte.manager import MANAGER_ROLE, roster_markdown
from harness.llm import ScriptedLLMClient
from harness.observability.audit import AuditLedger
from harness.runtime import build_agent, build_broker


def test_manager_always_present_and_first():
    reg = FTERegistry.discover(load_settings())
    roles = [f.role for f in reg.all()]
    assert roles[0] == MANAGER_ROLE
    assert reg.by_role(MANAGER_ROLE) is not None


def test_manager_present_even_with_empty_ftes(tmp_path):
    # No agent folders at all -> the Manager is still synthesised.
    reg = FTERegistry.discover(load_settings(), ftes_dir=tmp_path)
    assert [f.role for f in reg.all()] == [MANAGER_ROLE]
    m = reg.by_role(MANAGER_ROLE)
    assert "delegate" in m.manifest.tools.allow
    assert m.system_prompt_text()  # embedded prompt works without a folder


def test_manager_may_call_anyone_via_wildcard():
    s = load_settings()
    assert s.matrix.may_call(MANAGER_ROLE, "Recon")
    assert s.matrix.may_call(MANAGER_ROLE, "Reporter")
    assert s.matrix.may_call(MANAGER_ROLE, "SomeFutureAgent")  # wildcard
    # but the wildcard is only the Manager's; others stay default-deny
    assert not s.matrix.may_call("Reporter", "Recon")


def test_roster_lists_every_agent_purpose():
    reg = FTERegistry.discover(load_settings())
    roster = roster_markdown(reg.all())
    assert "Team roster" in roster
    for role in ["Recon", "Scanner", "Reporter"]:
        assert role in roster
    assert MANAGER_ROLE not in roster.split("\n", 1)[1]  # the Manager isn't in its own roster


def test_manager_activates_a_specialist(tmp_path):
    settings = load_settings()
    reg = FTERegistry.discover(settings)
    ws = tmp_path / "ws"
    ws.mkdir()
    ledger = AuditLedger(tmp_path / "ledger.jsonl")

    scripts = {
        "Manager": [
            'ACTION: {"tool": "delegate", "args": {"role": "Recon", "task": "map example.com"}}',
            "FINAL: I asked Recon; here is what it found.",
        ],
        "Recon": ["FINAL: found www, api, mail subdomains"],
    }

    def llm_for(role):
        return ScriptedLLMClient(replies=list(scripts.get(role, ["FINAL: ok"])))

    broker = build_broker(settings, reg, llm_for, workspace=ws, ledger=ledger)
    manager = build_agent(
        reg.by_role("Manager"),
        llm_for("Manager"),
        settings,
        workspace=ws,
        ledger=ledger,
        broker=broker,
        roster=roster_markdown(reg.all()),
    )
    result = manager.run("please map example.com")
    assert result.tool_calls[0].tool == "delegate"
    assert result.tool_calls[0].allowed is True
    assert "subdomains" in result.tool_calls[0].observation
    # the delegation is audited as Manager -> Recon
    a2a = [e for e in ledger.read() if e.get("type") == "a2a_delegation" and e["effect"] == "allow"]
    assert a2a and a2a[0]["caller"] == "Manager" and a2a[0]["callee"] == "Recon"
