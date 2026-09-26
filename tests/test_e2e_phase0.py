"""Offline end-to-end test for Phase 0.

The global Definition of Done asks each phase for one offline end-to-end test
that needs no network or API keys. Phase 0 has no LLM call yet (the loop lands
in Phase 1), so the "end to end" here is the full OPERATOR path:

    shipped settings on disk  ->  load + validate + cross-reference
                              ->  CLI renders the fortress correctly

To demonstrate the mocked-LLM pattern that later phases build on, we also stand
up a tiny fake, deterministic LLM client and assert it needs no network. From
Phase 1 the real loop is driven by exactly this kind of mock in tests.
"""

from __future__ import annotations

from typer.testing import CliRunner

from harness.cli import app
from harness.config import load_settings

runner = CliRunner()


class FakeLLM:
    """A stand-in for the provider-agnostic client arriving in Phase 1.

    Returns canned completions with zero network access, so the agent loop can
    be tested deterministically and offline once it exists.
    """

    def __init__(self, scripted: list[str]) -> None:
        self._scripted = list(scripted)
        self.calls: list[str] = []

    def complete(self, prompt: str) -> str:
        self.calls.append(prompt)
        return self._scripted.pop(0) if self._scripted else ""


def test_phase0_operator_path_offline():
    # 1. The shipped fortress config loads, validates and cross-references.
    settings = load_settings()
    assert settings.harness.fortress.name == "AgentFortress"
    # default profile referenced by harness.yaml really exists (cross-ref check).
    assert settings.harness.fortress.default_guardrail_profile in settings.guardrail_profiles

    # 2. The operator can inspect every surface via the CLI, no keys required.
    assert runner.invoke(app, ["backends"]).exit_code == 0
    assert runner.invoke(app, ["list"]).exit_code == 0
    configure = runner.invoke(app, ["configure"])
    assert configure.exit_code == 0
    assert "Configuration is valid." in configure.stdout


def test_fake_llm_is_deterministic_and_offline():
    llm = FakeLLM(scripted=["hello", "world"])
    assert llm.complete("a") == "hello"
    assert llm.complete("b") == "world"
    assert llm.complete("c") == ""  # exhausted -> empty, never a network call
    assert llm.calls == ["a", "b", "c"]
