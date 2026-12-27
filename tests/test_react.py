"""ReAct loop tests - Phase 2. Offline, driven by a scripted model."""

from __future__ import annotations

from harness.llm import ScriptedLLMClient
from harness.loop import ReActAgent, parse_step
from harness.tools import GLOBAL_REGISTRY, ToolContext


def test_parse_action_and_final():
    action, final = parse_step('ACTION: {"tool": "read", "args": {"path": "a.txt"}}')
    assert final is None and action["tool"] == "read"
    action, final = parse_step("FINAL: all done")
    assert action is None and final == "all done"
    # Fenced JSON is tolerated.
    action, _ = parse_step('ACTION: ```json\n{"tool": "list", "args": {}}\n```')
    assert action["tool"] == "list"
    # No markers -> whole text is the final answer.
    _, final = parse_step("just a plain answer")
    assert final == "just a plain answer"


def test_react_executes_granted_tool_then_finalizes(tmp_path):
    (tmp_path / "notes.txt").write_text("the secret is 42", encoding="utf-8")
    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "read", "args": {"path": "notes.txt"}}',
            "FINAL: the note says the secret is 42",
        ]
    )
    agent = ReActAgent(
        llm,
        GLOBAL_REGISTRY,
        ToolContext(workspace=tmp_path),
        base_system_prompt="You are a helper.",
        tool_grants=["read", "list"],
        step_budget=10,
    )
    result = agent.run("what is in notes.txt?")
    assert result.steps == 2
    assert "42" in result.final
    assert result.tool_calls[0].tool == "read"
    assert result.tool_calls[0].allowed is True
    assert "the secret is 42" in result.tool_calls[0].observation


def test_react_denies_ungranted_tool_without_executing(tmp_path):
    # 'write' is NOT granted; the loop must refuse to run it.
    llm = ScriptedLLMClient(
        replies=[
            'ACTION: {"tool": "write", "args": {"path": "x.txt", "content": "boom"}}',
            "FINAL: understood, I could not write",
        ]
    )
    agent = ReActAgent(
        llm,
        GLOBAL_REGISTRY,
        ToolContext(workspace=tmp_path),
        base_system_prompt="You are a helper.",
        tool_grants=["read"],  # write withheld
        step_budget=10,
    )
    result = agent.run("please write a file")
    assert result.tool_calls[0].allowed is False
    assert "not in this FTE's grant list" in result.tool_calls[0].observation
    assert not (tmp_path / "x.txt").exists()  # the denied tool never executed


def test_react_respects_step_budget(tmp_path):
    # Always emits an action -> never finalises -> must stop at the budget.
    llm = ScriptedLLMClient(responder=lambda msgs: 'ACTION: {"tool": "list", "args": {}}')
    agent = ReActAgent(
        llm,
        GLOBAL_REGISTRY,
        ToolContext(workspace=tmp_path),
        base_system_prompt="loop forever",
        tool_grants=["list"],
        step_budget=3,
    )
    result = agent.run("go")
    assert result.stopped_reason == "budget"
    assert result.steps == 3


def test_react_stops_when_resource_budget_exhausted(tmp_path):
    # LLM10: when the session budget is spent, the loop ends BEFORE any model call.
    calls = {"n": 0}

    def responder(msgs):
        calls["n"] += 1
        return "FINAL: should never be produced"

    agent = ReActAgent(
        ScriptedLLMClient(responder=responder),
        GLOBAL_REGISTRY,
        ToolContext(workspace=tmp_path),
        base_system_prompt="helper",
        tool_grants=["read"],
        step_budget=10,
        budget_check=lambda: (True, "session cost budget exhausted ($9.99 >= $5.00)"),
    )
    result = agent.run("do something expensive")
    assert result.stopped_reason == "resource_budget"
    assert "budget exhausted" in result.final
    assert calls["n"] == 0  # the model was never called — a real stop, not a soft cap
