"""Component 1 (Loop) tests - Phase 1.

The headline test proves the Definition of Done: the FULL history is replayed to
the model on every turn, which is what makes a stateless model behave as a
stateful agent.
"""

from __future__ import annotations

import pytest

from harness.llm import Message, ScriptedLLMClient
from harness.loop import LoopBudgetError, Session


def _roles_contents(msgs):
    return [(m.role, m.content) for m in msgs]


def test_full_history_replayed_across_turns():
    llm = ScriptedLLMClient(replies=["a1", "a2", "a3"])
    session = Session(llm, Message("system", "SYS"), step_budget=10)

    assert session.send("u1") == "a1"
    assert session.send("u2") == "a2"
    assert session.send("u3") == "a3"

    # Turn 1 saw only the system prompt + first user message.
    assert _roles_contents(llm.calls[0]) == [("system", "SYS"), ("user", "u1")]
    # Turn 2 saw the entire prior exchange plus the new user message.
    assert _roles_contents(llm.calls[1]) == [
        ("system", "SYS"),
        ("user", "u1"),
        ("assistant", "a1"),
        ("user", "u2"),
    ]
    # Turn 3 saw everything again - the loop never drops history.
    assert _roles_contents(llm.calls[2]) == [
        ("system", "SYS"),
        ("user", "u1"),
        ("assistant", "a1"),
        ("user", "u2"),
        ("assistant", "a2"),
        ("user", "u3"),
    ]
    assert session.model_calls == 3
    assert len(session.messages) == 1 + 3 * 2  # system + 3 (user, assistant) pairs


def test_transcript_is_a_copy():
    llm = ScriptedLLMClient(replies=["ok"])
    session = Session(llm, Message("system", "SYS"))
    session.send("hi")
    t = session.transcript()
    t.append(Message("user", "mutation"))
    assert len(session.messages) == 3  # unaffected by mutating the copy


def test_step_budget_enforced():
    llm = ScriptedLLMClient(replies=["a1", "a2"])
    session = Session(llm, Message("system", "SYS"), step_budget=1)
    assert session.send("u1") == "a1"
    with pytest.raises(LoopBudgetError, match="step budget"):
        session.send("u2")
