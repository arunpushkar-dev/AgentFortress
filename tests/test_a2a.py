"""A2A broker tests - Phase 7. Offline."""

from __future__ import annotations

from harness.a2a import A2ABroker, AgentCard, FortressIdentity
from harness.a2a.message import A2AMessage
from harness.config import InteractionMatrix, load_settings
from harness.guardrails import Action, EvalContext, GuardrailEngine


def test_identity_sign_verify():
    ident = FortressIdentity(key=b"unit-test-key")
    sig = ident.sign("hello")
    assert ident.verify("hello", sig)
    assert not ident.verify("tampered", sig)


def test_message_size_bound():
    small = A2AMessage("A", "B", "task", 1, "n")
    assert not small.oversized()
    big = A2AMessage("A", "B", "x" * 20000, 1, "n")
    assert big.oversized()


def test_collaboration_guardrail_matrix_and_depth():
    prof = load_settings().guardrail_profiles["read-only"]
    eng = GuardrailEngine()
    # Allowed by matrix meta:
    a = Action.delegation("Recon", "Scanner")
    a.meta.update(matrix_allows=True, callee_callable=True)
    assert eng.evaluate(a, prof, EvalContext(delegation_depth=0)).effect == "allow"
    # Not on matrix -> deny (ASI07):
    b = Action.delegation("Reporter", "Recon")
    b.meta.update(matrix_allows=False, callee_callable=True)
    assert eng.evaluate(b, prof, EvalContext(delegation_depth=0)).effect == "deny"
    # Depth cap -> deny (ASI08):
    c = Action.delegation("Recon", "Scanner")
    c.meta.update(matrix_allows=True, callee_callable=True)
    d = eng.evaluate(c, prof, EvalContext(delegation_depth=3))
    assert d.effect == "deny" and d.control == "ASI08"


class _FakeAgent:
    def __init__(self, answer: str) -> None:
        self._answer = answer

    def run(self, task: str):
        return type("R", (), {"final": f"{self._answer} (task={task})"})()


def _broker(matrix_pairs, cards, factory):
    settings = load_settings()
    matrix = InteractionMatrix(allowed=matrix_pairs)
    profiles = {role: settings.guardrail_profiles["read-only"] for role in cards}
    eng = GuardrailEngine()
    return A2ABroker(cards, matrix, eng, profiles, factory, identity=FortressIdentity(key=b"k"))


def test_broker_allows_matrix_delegation():
    cards = {
        "Recon": AgentCard("Recon", "🐰", "recon"),
        "Scanner": AgentCard("Scanner", "🔍", "scan", callable_by_peers=True),
    }
    broker = _broker({"Recon": ["Scanner"]}, cards, lambda role, depth: _FakeAgent("scanned"))
    res = broker.delegate("Recon", "Scanner", "confirm host", depth=0)
    assert res.ok and "scanned" in res.result


def test_broker_denies_offmatrix_delegation():
    cards = {
        "Reporter": AgentCard("Reporter", "📝", "report"),
        "Recon": AgentCard("Recon", "🐰", "r"),
    }
    broker = _broker({"Reporter": []}, cards, lambda role, depth: _FakeAgent("x"))
    res = broker.delegate("Reporter", "Recon", "do recon", depth=0)
    assert not res.ok and "matrix" in res.reason.lower()


def test_broker_denies_non_callable_peer():
    cards = {
        "Recon": AgentCard("Recon", "🐰", "r"),
        "Scanner": AgentCard("Scanner", "🔍", "s", callable_by_peers=False),
    }
    broker = _broker({"Recon": ["Scanner"]}, cards, lambda role, depth: _FakeAgent("x"))
    res = broker.delegate("Recon", "Scanner", "t", depth=0)
    assert not res.ok and "callable" in res.reason.lower()


def test_broker_enforces_depth_cap():
    cards = {"Recon": AgentCard("Recon", "🐰", "r"), "Scanner": AgentCard("Scanner", "🔍", "s")}
    broker = _broker({"Recon": ["Scanner"]}, cards, lambda role, depth: _FakeAgent("x"))
    res = broker.delegate("Recon", "Scanner", "t", depth=3)
    assert not res.ok and "depth" in res.reason.lower()


def test_delegate_tool_coerces_structured_task():
    """A model may pass the task as a structured object (Goal/Background/...); the
    delegate tool must flatten it to a signable string, not crash the delegation."""
    import pathlib

    import harness.tools.a2a_tools  # noqa: F401 — registers the `delegate` tool
    from harness.a2a.broker import DelegationResult
    from harness.tools import GLOBAL_REGISTRY
    from harness.tools.base import ToolContext

    seen = {}

    class FakeBroker:
        def delegate(self, caller, role, task, depth):
            seen["task"] = task
            return DelegationResult(True, result="done")

    ctx = ToolContext(workspace=pathlib.Path("."))
    ctx.extras.update(broker=FakeBroker(), role="Manager", delegation_depth=0)
    res = GLOBAL_REGISTRY.execute(
        "delegate", {"role": "Recon", "task": {"Goal": "hi", "Limits": "short"}}, ctx
    )
    assert res.ok
    assert isinstance(seen["task"], str)
    assert "Goal: hi" in seen["task"] and "Limits: short" in seen["task"]
