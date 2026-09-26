"""Component 4 (Environment) tests - Phase 5. Offline (LocalSandboxRunner)."""

from __future__ import annotations

from harness.environment import LocalSandboxRunner, Sandbox, ScopeStore, program_of
from harness.guardrails import Action, EvalContext, GuardrailEngine
from harness.guardrails.profiles import ExecutionRules, GuardrailProfile


def test_program_of():
    assert program_of("nmap -sV example.com") == "nmap"
    assert program_of("/usr/bin/rm -rf x") == "rm"
    assert program_of("") == ""


def test_sandbox_allows_allowlisted_program(tmp_path):
    rules = ExecutionRules(shell_allowlist=["echo"], shell_denylist=["rm"])
    sb = Sandbox(rules, LocalSandboxRunner()).bind(tmp_path)
    res = sb.exec("echo hello")
    assert res.ok and "hello" in res.stdout


def test_sandbox_blocks_denylisted_program(tmp_path):
    rules = ExecutionRules(shell_allowlist=["echo"], shell_denylist=["rm"])
    sb = Sandbox(rules, LocalSandboxRunner()).bind(tmp_path)
    res = sb.exec("rm -rf something")
    assert res.blocked and "deny-listed" in res.reason


def test_sandbox_blocks_non_allowlisted_program(tmp_path):
    rules = ExecutionRules(shell_allowlist=["echo"])
    sb = Sandbox(rules, LocalSandboxRunner()).bind(tmp_path)
    res = sb.exec("curl http://x")
    assert res.blocked and "allow-list" in res.reason


# --- execution guardrail check --------------------------------------------- #


def test_execution_check_requires_sandbox():
    prof = GuardrailProfile(name="t", execution=ExecutionRules(sandbox_required=True))
    eng = GuardrailEngine()
    a = Action.sandbox_command("nmap x")  # no sandbox_present meta
    assert eng.evaluate(a, prof).effect == "deny"


def test_execution_check_shell_lists():
    prof = GuardrailProfile(
        name="t",
        execution=ExecutionRules(
            sandbox_required=False, shell_allowlist=["nmap"], shell_denylist=["rm"]
        ),
    )
    eng = GuardrailEngine()
    assert eng.evaluate(Action.sandbox_command("rm -rf /"), prof).effect == "deny"
    assert eng.evaluate(Action.sandbox_command("nmap x"), prof).effect == "allow"
    assert eng.evaluate(Action.sandbox_command("wget x"), prof).effect == "deny"


# --- autonomy / human-approval --------------------------------------------- #


def test_autonomy_needs_approval_then_allows():
    prof = GuardrailProfile(name="t")
    prof.autonomy.human_approval_required_for = ["any_active_scan"]
    eng = GuardrailEngine()
    a = Action.approval("any_active_scan")
    assert eng.evaluate(a, prof).effect == "needs_approval"
    approved = EvalContext(approvals=["any_active_scan"])
    assert eng.evaluate(a, prof, approved).effect == "allow"


# --- scope authorization store --------------------------------------------- #


def test_scope_store_roundtrip(tmp_path):
    store = ScopeStore(tmp_path / "scopes.json")
    assert store.is_authorized("example.com") is False
    store.authorize("example.com", ["target:read", "scan:active"], "alice", "ticket-1")
    assert store.is_authorized("example.com") is True
    assert store.is_authorized("example.com", "scan:active") is True
    assert store.is_authorized("example.com", "nope") is False
    assert store.revoke("example.com") is True
    assert store.is_authorized("example.com") is False
