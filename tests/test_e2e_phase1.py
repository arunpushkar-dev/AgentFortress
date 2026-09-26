"""Offline end-to-end test for Phase 1 (Component 1: Loop).

Drives the whole slice with a scripted, deterministic LLM - no network, no keys:

    settings -> FTE registry -> resolve backend (persisted) -> build session
             -> multi-turn conversation with FULL history replay each turn.
"""

from __future__ import annotations

from harness.config import load_settings
from harness.fte import FTERegistry, FTEState, save_fte_state
from harness.llm import ScriptedLLMClient
from harness.loop import build_session


def test_phase1_bare_loop_end_to_end(tmp_path):
    settings = load_settings()
    registry = FTERegistry.discover(settings)
    fte = registry.get("_template")

    # Persist a backend choice (as the setup wizard would), isolated to tmp.
    save_fte_state(
        "_template", FTEState(backend="ollama", model="llama3.1:8b"), state_dir_override=tmp_path
    )
    assert fte.resolve_backend(settings, tmp_path) == ("ollama", "llama3.1:8b")

    # A scripted "model" that simply reports how many messages it was given -
    # a clean way to observe the growing, replayed history.
    llm = ScriptedLLMClient(responder=lambda msgs: f"got {len(msgs)} messages")
    session = build_session(fte, llm, settings)

    # The system message carries the FTE's intent (injected by the loop).
    assert session.messages[0].role == "system"
    assert "Intent" in session.messages[0].content
    assert "purpose" in session.messages[0].content  # from the template intent

    session.send("first")
    session.send("second")
    session.send("third")

    # Each turn the model saw one more (user, assistant) pair than the last.
    assert llm.calls[0][-1].content == "first"
    assert len(llm.calls[0]) == 2  # system + first
    assert len(llm.calls[1]) == 4  # + assistant + second
    assert len(llm.calls[2]) == 6  # + assistant + third
    assert session.model_calls == 3
