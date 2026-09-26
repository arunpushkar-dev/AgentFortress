"""The guardrail engine: evaluate an Action against a GuardrailProfile.

Design laws (from the brief):
  * Deny-list beats allow-list.
  * Fail-closed: any check error, or any ambiguity, denies the action.
  * Everything auditable: every decision is appended to the ledger when the
    profile's ``audit.log_all_decisions`` is set.

The engine is a thin aggregator over independent *check* functions (one module
per OWASP control family under ``checks/``). Each check returns a Decision or
None (abstain). The engine combines them: any deny wins; else any needs_approval;
else allow.
"""

from __future__ import annotations

from collections.abc import Callable

from harness.guardrails.checks import (
    autonomy_check,
    collaboration_check,
    execution_check,
    input_check,
    memory_check,
    resources_check,
    tools_check,
)
from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import Action, Decision, EvalContext
from harness.observability.audit import AuditLedger

# A check: (action, profile, ctx) -> Decision | None
Check = Callable[[Action, GuardrailProfile, EvalContext], Decision | None]

# Checks accumulate as components land. Each abstains (returns None) on action
# kinds it does not own, so adding one never affects unrelated actions.
#   Phase 3: tools (ASI02), resources (LLM10)
#   Phase 4: input (ASI01/LLM01/LLM10)
#   Phase 5: execution (ASI05), autonomy (ASI09/ASI10)
DEFAULT_CHECKS: list[Check] = [
    tools_check.check,
    resources_check.check,
    input_check.check,
    execution_check.check,
    autonomy_check.check,
    memory_check.check,
    collaboration_check.check,
]


class GuardrailEngine:
    """Evaluates actions against a profile and records every decision."""

    def __init__(
        self,
        checks: list[Check] | None = None,
        ledger: AuditLedger | None = None,
    ) -> None:
        self.checks = list(checks) if checks is not None else list(DEFAULT_CHECKS)
        self.ledger = ledger

    def evaluate(
        self,
        action: Action,
        profile: GuardrailProfile,
        ctx: EvalContext | None = None,
        *,
        actor: str = "",
    ) -> Decision:
        ctx = ctx or EvalContext()
        decision = self._decide(action, profile, ctx)
        self._audit(action, profile, decision, actor)
        return decision

    def _decide(self, action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision:
        collected: list[Decision] = []
        for check in self.checks:
            try:
                result = check(action, profile, ctx)
            except Exception as exc:  # noqa: BLE001 - fail CLOSED on any check error
                return Decision.deny("ENGINE", f"guardrail check errored: {exc}")
            if result is not None:
                collected.append(result)

        # Deny wins; then needs_approval; then allow. No opinion at all -> deny
        # (fail-closed): the engine only permits actions a check has vouched for.
        for d in collected:
            if d.effect == "deny":
                return d
        for d in collected:
            if d.effect == "needs_approval":
                return d
        for d in collected:
            if d.effect == "allow":
                return d
        return Decision.deny("ENGINE", f"no guardrail check permitted action '{action.kind}'")

    def _audit(
        self, action: Action, profile: GuardrailProfile, decision: Decision, actor: str
    ) -> None:
        if self.ledger is None or not profile.audit.log_all_decisions:
            return
        self.ledger.append(
            {
                "type": "guardrail_decision",
                "actor": actor,
                "profile": profile.name,
                "action": {
                    "kind": action.kind,
                    "tool": action.tool,
                    "args": action.args,
                    "command": action.command,
                    "peer": action.peer,
                    "label": action.label,
                },
                "decision": decision.as_dict(),
            }
        )


class SessionGuard:
    """Per-session enforcement point wired into the ReAct loop's gate.

    Holds the engine, the FTE's profile and tool grants, and the live per-turn
    counter. Its :meth:`gate` matches the loop's ``Gate`` signature.
    """

    def __init__(
        self,
        engine: GuardrailEngine,
        profile: GuardrailProfile,
        fte_tool_grants: list[str],
        *,
        actor: str = "",
    ) -> None:
        self.engine = engine
        self.profile = profile
        self.fte_tool_grants = list(fte_tool_grants)
        self.actor = actor
        self.tool_calls_this_turn = 0

    def gate(self, tool_name: str, args: dict) -> tuple[bool, str]:
        ctx = EvalContext(
            tool_calls_this_turn=self.tool_calls_this_turn,
            fte_tool_grants=self.fte_tool_grants,
        )
        decision = self.engine.evaluate(
            Action.tool_call(tool_name, args), self.profile, ctx, actor=self.actor
        )
        if decision.allowed:
            self.tool_calls_this_turn += 1
        return decision.allowed, decision.reason
