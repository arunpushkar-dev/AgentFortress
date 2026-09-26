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
