"""Guardrail engine tests - Phase 3. Offline.

Proves the core laws: deny-list beats allow-list, least agency, fail-closed,
resource caps, and that every decision is audit-logged.
"""

from __future__ import annotations

from harness.config import load_settings
from harness.guardrails import Action, EvalContext, GuardrailEngine
from harness.guardrails.engine import SessionGuard
from harness.observability.audit import AuditLedger


def _profiles():
    s = load_settings()
    return s.guardrail_profiles


def test_denylist_beats_allowlist():
    # delete_dir is neither on pentest-active.allow; and explicitly denied.
    prof = _profiles()["pentest-active"]
    eng = GuardrailEngine()
    d = eng.evaluate(Action.tool_call("delete_dir"), prof)
    assert d.effect == "deny" and d.control == "ASI02"


def test_allowlist_blocks_unlisted_tool():
    prof = _profiles()["read-only"]
    eng = GuardrailEngine()
    assert eng.evaluate(Action.tool_call("port_scan"), prof).effect == "deny"
    assert eng.evaluate(Action.tool_call("read"), prof).effect == "allow"


def test_least_agency_fte_grant_required():
    prof = _profiles()["pentest-active"]  # allows port_scan at profile level
    eng = GuardrailEngine()
    ctx = EvalContext(fte_tool_grants=["read", "write"])  # but FTE wasn't granted it
    d = eng.evaluate(Action.tool_call("port_scan"), prof, ctx)
    assert d.effect == "deny"
    assert "grant list" in d.reason


def test_fail_closed_on_check_error():
    prof = _profiles()["default"]

    def boom(action, profile, ctx):
        raise RuntimeError("kaboom")

    eng = GuardrailEngine(checks=[boom])
    d = eng.evaluate(Action.tool_call("read"), prof)
    assert d.effect == "deny" and d.control == "ENGINE"


def test_fail_closed_when_no_check_permits():
    prof = _profiles()["default"]
    eng = GuardrailEngine(checks=[])  # nobody vouches -> deny
    assert eng.evaluate(Action.tool_call("read"), prof).effect == "deny"


def test_resource_cap_per_turn():
    prof = _profiles()["read-only"]
    eng = GuardrailEngine()
    over = EvalContext(tool_calls_this_turn=prof.resources.max_tool_calls_per_turn)
    d = eng.evaluate(Action.tool_call("read"), prof, over)
    assert d.effect == "deny" and d.control == "LLM10"


def test_every_decision_is_audit_logged(tmp_path):
    prof = _profiles()["pentest-active"]
    ledger = AuditLedger(tmp_path / "ledger.jsonl")
    eng = GuardrailEngine(ledger=ledger)
    eng.evaluate(Action.tool_call("read"), prof, actor="Recon")
    eng.evaluate(Action.tool_call("delete_dir"), prof, actor="Recon")
    events = ledger.read()
    assert len(events) == 2
    assert events[0]["type"] == "guardrail_decision"
    assert events[1]["decision"]["effect"] == "deny"
    assert events[0]["actor"] == "Recon"


def test_session_guard_gate_increments_only_on_allow():
    prof = _profiles()["read-only"]
    guard = SessionGuard(GuardrailEngine(), prof, ["read", "write"])
    ok, _ = guard.gate("read", {})
    assert ok and guard.tool_calls_this_turn == 1
    ok, reason = guard.gate("bash", {})  # denied (not granted + not allowed)
    assert not ok and guard.tool_calls_this_turn == 1  # not incremented on deny


# --------------------------------------------------------------------------- #
# LLM10 session resource budgets (IMP-008)
# --------------------------------------------------------------------------- #


def test_session_budget_helper_all_caps():
    from harness.guardrails.checks.resources_check import session_budget_exceeded
    from harness.guardrails.profiles import ResourceRules

    r = ResourceRules(
        max_cost_usd_per_session=1.0, max_tokens_per_session=100, max_wall_clock_s_per_session=10.0
    )
    assert session_budget_exceeded(r, cost_usd=0.5, tokens=50, elapsed_s=5.0) is None
    assert "cost" in session_budget_exceeded(r, cost_usd=1.0, tokens=0, elapsed_s=0.0)
    assert "token" in session_budget_exceeded(r, cost_usd=0.0, tokens=100, elapsed_s=0.0)
    assert "wall-clock" in session_budget_exceeded(r, cost_usd=0.0, tokens=0, elapsed_s=10.0)
    # 0 caps mean "unlimited" (opt-in).
    unlimited = ResourceRules(max_cost_usd_per_session=0.0)
    assert session_budget_exceeded(unlimited, cost_usd=1e9, tokens=10**9, elapsed_s=1e9) is None


def test_engine_denies_over_cost_budget():
    prof = _profiles()["read-only"]  # cost cap 5.0; 'read' is allowed
    eng = GuardrailEngine()
    cap = prof.resources.max_cost_usd_per_session
    over = EvalContext(session_cost_usd=cap + 1.0)
    d = eng.evaluate(Action.tool_call("read"), prof, over)
    assert d.effect == "deny" and d.control == "LLM10" and "cost" in d.reason
    # Under budget, the same allowed tool is permitted.
    assert eng.evaluate(Action.tool_call("read"), prof, EvalContext()).effect == "allow"


def test_session_guard_enforces_budget_from_live_metrics(tmp_path):
    prof = _profiles()["read-only"]
    ledger = AuditLedger(tmp_path / "l.jsonl")

    class _M:  # stand-in for the Component-6 Metrics object the observer updates
        cost_usd = 9.99
        tokens_in = 0
        tokens_out = 0

    guard = SessionGuard(GuardrailEngine(ledger=ledger), prof, ["read"], actor="T", metrics=_M())
    ok, reason = guard.gate("read", {})  # 'read' is allowed, but budget is spent
    assert not ok and "cost" in reason
    exhausted, why = guard.budget_status()
    assert exhausted and "cost" in why
    # The stop is audited (once) to the ledger for accountability.
    assert any(e["type"] == "resource_budget_stop" for e in ledger.read())
