"""The A2A broker - the fortress gatehouse for inter-agent delegation.

The broker (NOT the agent) decides who may talk to whom. Every delegation:
  1. is evaluated by the guardrail engine against the CALLER's profile
     (interaction matrix, callee callable?, delegation-depth cap) - ASI07/ASI08;
  2. is wrapped in a signed, size-bounded message (integrity + origin) - ASI07;
  3. runs the callee via an injected agent factory at depth+1, inheriting the
     caller's scope authorizations;
  4. is recorded to the audit ledger.

The agent factory is injected so this module never imports the runtime (no
cycles); ``harness.runtime.build_broker`` supplies the real one.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass

from harness.a2a.cards import AgentCard
from harness.a2a.identity import FortressIdentity
from harness.a2a.message import A2AMessage
from harness.config import InteractionMatrix
from harness.guardrails.engine import GuardrailEngine
from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import Action, EvalContext
from harness.observability.audit import AuditLedger

# agent_factory(callee_role, depth) -> object exposing .run(task) -> object with .final
AgentFactory = Callable[[str, int], object]


@dataclass
class DelegationResult:
    ok: bool
    result: str = ""
    reason: str = ""


class A2ABroker:
    def __init__(
        self,
        cards: dict[str, AgentCard],
        matrix: InteractionMatrix,
        engine: GuardrailEngine,
        profiles: dict[str, GuardrailProfile],
        agent_factory: AgentFactory,
        *,
        identity: FortressIdentity | None = None,
        ledger: AuditLedger | None = None,
    ) -> None:
        self.cards = cards
        self.matrix = matrix
        self.engine = engine
        self.profiles = profiles  # caller_role -> its guardrail profile
        self.agent_factory = agent_factory
        self.identity = identity or FortressIdentity()
        self.ledger = ledger

    def discover(self) -> list[AgentCard]:
        """Agent-card discovery (analogous to a directory of /.well-known cards)."""
        return list(self.cards.values())

    def delegate(
        self, caller_role: str, callee_role: str, task: str, depth: int
    ) -> DelegationResult:
        callee_card = self.cards.get(callee_role)
        matrix_allows = self.matrix.may_call(caller_role, callee_role)
        callee_callable = callee_card is not None and callee_card.callable_by_peers

        # 1. Guardrail decision against the CALLER's profile (default deny).
        profile = self.profiles.get(caller_role)
        if profile is None:
            self._audit(caller_role, callee_role, "deny", "unknown caller profile")
            return DelegationResult(False, reason=f"no profile for caller '{caller_role}'")

        action = Action.delegation(caller_role, callee_role)
        action.meta.update(matrix_allows=matrix_allows, callee_callable=callee_callable)
        decision = self.engine.evaluate(
            action, profile, EvalContext(delegation_depth=depth), actor=caller_role
        )
        if not decision.allowed:
            return DelegationResult(False, reason=decision.reason)

        if callee_card is None:
            return DelegationResult(False, reason=f"no such peer '{callee_role}'")

        # 2. Sign + verify a size-bounded message (ASI07).
        msg = A2AMessage(caller_role, callee_role, task, depth + 1, secrets.token_hex(8))
        if msg.oversized():
            self._audit(caller_role, callee_role, "deny", "message too large")
            return DelegationResult(False, reason="delegation task exceeds size bound")
        msg.signature = self.identity.sign(msg.canonical())
        if not self.identity.verify(msg.canonical(), msg.signature):  # pragma: no cover
            return DelegationResult(False, reason="message signature verification failed")

        # 3. Run the callee at depth+1 (inherits caller scope via the factory).
        callee_agent = self.agent_factory(callee_role, depth + 1)
        result = callee_agent.run(task)
        final = getattr(result, "final", str(result))
        self._audit(caller_role, callee_role, "allow", "delegated", nonce=msg.nonce)
        return DelegationResult(True, result=final)

    def _audit(self, caller: str, callee: str, effect: str, reason: str, **extra) -> None:
        if self.ledger is None:
            return
        self.ledger.append(
            {
                "type": "a2a_delegation",
                "caller": caller,
                "callee": callee,
                "effect": effect,
                "reason": reason,
                **extra,
            }
        )
