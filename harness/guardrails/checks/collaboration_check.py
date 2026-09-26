"""Collaboration check - ASI07 (insecure inter-agent comms) / ASI08 (cascading).

For a delegation: enforce the interaction matrix (default deny), the callee's
'callable_by_peers' flag, and the delegation-depth cap. The broker precomputes
matrix/callable booleans into the action meta so this check stays pure.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import DELEGATION, Action, Decision, EvalContext


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != DELEGATION:
        return None
    collab = profile.collaboration

    # ASI08: cap the delegation depth to prevent cascading loops.
    if ctx.delegation_depth >= collab.max_delegation_depth:
        return Decision.deny(
            "ASI08", f"delegation depth cap reached ({collab.max_delegation_depth})"
        )

    # ASI07: the fortress interaction matrix governs who may call whom.
    if collab.allowed_peers_from_matrix_only and not action.meta.get("matrix_allows", False):
        caller = action.meta.get("caller_role", "?")
        return Decision.deny("ASI07", f"'{caller}' may not delegate to '{action.peer}' (matrix)")

    if not action.meta.get("callee_callable", True):
        return Decision.deny("ASI07", f"'{action.peer}' is not callable by peers")

    return Decision.allow("ASI07", f"delegation to '{action.peer}' permitted")
