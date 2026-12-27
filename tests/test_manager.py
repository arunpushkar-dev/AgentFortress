"""The built-in Manager orchestrator - tests. Offline."""

from __future__ import annotations

from harness.config import load_settings
from harness.fte import FTERegistry
from harness.fte.manager import MANAGER_ROLE, roster_markdown
from harness.llm import ScriptedLLMClient
from harness.loop.react import _is_deferral
from harness.observability.audit import AuditLedger
from harness.runtime import build_agent, build_broker


def test_is_deferral_detects_promises_not_answers():
    assert _is_deferral("I will research this topic. Let's begin.")
    assert _is_deferral("Let me gather the information. Please hold on.")
    assert not _is_deferral("CVE-2026-109618 is a PHP RCE; mitigation: upgrade.")
    # a step that already acts (has an ACTION) is never a deferral
    assert not _is_deferral('ACTION: {"tool": "delegate", "args": {}}')


def test_loop_re_prompts_a_deferral_final(tmp_path):
    """A bare 'I'll do it later' final is NOT accepted: the loop nudges the model
    to act, and the real answer from the retry is what's returned."""
    settings = load_settings()
    reg = FTERegistry.discover(settings)
    ws = tmp_path / "ws"
    ws.mkdir()
    llm = ScriptedLLMClient(
        replies=[
            "FINAL: I will research this topic now. Let's begin.",  # deferral -> nudged
            "FINAL: Here is the completed research with the actual findings.",  # real answer
        ]
    )
    ra = build_agent(reg.by_role("Manager"), llm, settings, workspace=ws)
    res = ra.run("research something")
    assert "actual findings" in res.final
    assert "Let's begin" not in res.final  # the deferral was rejected, not returned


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


def test_roster_lists_every_specialist_and_excludes_manager():
    reg = FTERegistry.discover(load_settings())
    roster = roster_markdown(reg.all())
    assert "Team roster" in roster
    # Every non-Manager FTE currently in the harness appears in the roster.
    for f in reg.all():
        if f.role != MANAGER_ROLE:
            assert f.role in roster
    assert MANAGER_ROLE not in roster.split("\n", 1)[1]  # the Manager isn't in its own roster


def test_manager_activates_a_specialist(tmp_path):
    settings = load_settings()
    reg = FTERegistry.discover(settings)
    ws = tmp_path / "ws"
    ws.mkdir()
    ledger = AuditLedger(tmp_path / "ledger.jsonl")

    # Delegate to a real, discoverable specialist (the bundled Template FTE —
    # callable_by_peers, so the Manager's wildcard may activate it).
    scripts = {
        "Manager": [
            'ACTION: {"tool": "delegate", "args": {"role": "Template", "task": "do the task"}}',
            "FINAL: I asked the specialist; here is what it found.",
        ],
        "Template": ["FINAL: specialist completed the task"],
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
    result = manager.run("please do the task")
    assert result.tool_calls[0].tool == "delegate"
    assert result.tool_calls[0].allowed is True
    assert "completed the task" in result.tool_calls[0].observation
    # the delegation is audited as Manager -> Template
    a2a = [e for e in ledger.read() if e.get("type") == "a2a_delegation" and e["effect"] == "allow"]
    assert a2a and a2a[0]["caller"] == "Manager" and a2a[0]["callee"] == "Template"


# --------------------------------------------------------------------------- #
# Imported agents bridged in as delegatable peers (run in the sandbox).
# --------------------------------------------------------------------------- #


def test_roster_includes_imported_agents():
    reg = FTERegistry.discover(load_settings())
    imported = [{"token": "researcher", "purpose": "imported langchain agent", "runtime": "python"}]
    roster = roster_markdown(reg.all(), imported=imported)
    assert "Imported agents" in roster
    assert "**researcher**" in roster
    assert "delegate" in roster  # tells the Manager how to activate it


def test_manager_delegates_to_imported_peer(tmp_path):
    """The Manager activates an approved imported agent; the broker routes the call
    to the sandbox-run adapter (faked here) and returns its output — matrix + card +
    depth checks all still apply, and the delegation is audited like any other."""
    from types import SimpleNamespace

    from harness.a2a.cards import AgentCard

    settings = load_settings()
    reg = FTERegistry.discover(settings)
    ws = tmp_path / "ws"
    ws.mkdir()
    ledger = AuditLedger(tmp_path / "ledger.jsonl")

    token = "researcher"  # an imported agent's id == its delegation token
    scripts = {
        "Manager": [
            f'ACTION: {{"tool": "delegate", "args": {{"role": "{token}", "task": "find X"}}}}',
            "FINAL: the imported researcher reported back.",
        ],
    }

    def llm_for(role):
        return ScriptedLLMClient(replies=list(scripts.get(role, ["FINAL: ok"])))

    ran: dict = {}

    def imported_factory(role, _depth):
        if role == token:

            def _run(task):
                ran["task"] = task
                return SimpleNamespace(final="IMPORTED-RESULT: 3 sources found")

            return SimpleNamespace(run=_run)
        return None

    extra_cards = {
        token: AgentCard(role=token, icon="📦", intent="imported", callable_by_peers=True)
    }
    broker = build_broker(
        settings,
        reg,
        llm_for,
        workspace=ws,
        ledger=ledger,
        extra_cards=extra_cards,
        extra_factory=imported_factory,
    )
    manager = build_agent(
        reg.by_role("Manager"),
        llm_for("Manager"),
        settings,
        workspace=ws,
        ledger=ledger,
        broker=broker,
        roster=roster_markdown(reg.all(), imported=[{"token": token, "purpose": "imported"}]),
    )
    result = manager.run("research X")
    assert result.tool_calls[0].tool == "delegate"
    assert result.tool_calls[0].allowed is True
    assert "IMPORTED-RESULT" in result.tool_calls[0].observation
    assert ran.get("task") == "find X"  # the task reached the sandbox adapter
    a2a = [e for e in ledger.read() if e.get("type") == "a2a_delegation" and e["effect"] == "allow"]
    assert any(e["caller"] == "Manager" and e["callee"] == token for e in a2a)


def test_non_manager_cannot_delegate_to_imported(tmp_path):
    """Default-deny holds: only the Manager's wildcard may reach an imported peer."""
    from harness.a2a.cards import AgentCard

    settings = load_settings()
    reg = FTERegistry.discover(settings)
    token = "researcher"
    extra_cards = {
        token: AgentCard(role=token, icon="📦", intent="imported", callable_by_peers=True)
    }
    broker = build_broker(
        settings,
        reg,
        lambda r: ScriptedLLMClient(replies=["FINAL: ok"]),
        workspace=tmp_path,
        extra_cards=extra_cards,
        extra_factory=lambda role, _d: None,
    )
    # Recon has no wildcard and no matrix entry for the imported token -> refused.
    res = broker.delegate("Recon", token, "do it", 0)
    assert res.ok is False


def test_history_is_injected_into_agent(tmp_path):
    """Prior conversation turns are seeded so follow-ups keep context."""
    from harness.llm.base import Message

    settings = load_settings()
    reg = FTERegistry.discover(settings)
    ws = tmp_path / "ws"
    ws.mkdir()
    hist = [
        Message("user", "research php2shell"),
        Message("assistant", "php2shell is a PHP web shell used to gain remote access."),
    ]
    ra = build_agent(
        reg.by_role("Manager"),
        ScriptedLLMClient(replies=["FINAL: ok"]),
        settings,
        workspace=ws,
        conversation_history=hist,
    )
    roles = [m.role for m in ra.agent.messages]
    assert roles[:3] == ["system", "user", "assistant"]
    assert "php2shell is a PHP web shell" in ra.agent.messages[2].content
