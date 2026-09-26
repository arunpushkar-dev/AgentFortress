"""Autonomy check - ASI09 (human-agent trust) / ASI10 (rogue agents).

High-impact actions named in ``autonomy.human_approval_required_for`` pause for a
human 'yes'. If the required approval has been granted (recorded in the eval
context) the action proceeds; otherwise the engine returns needs_approval.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import Action, Decision, EvalContext


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    label = action.label
    if not label:
        return None
    if label not in profile.autonomy.human_approval_required_for:
        return None
    if label in ctx.approvals:
        return Decision.allow("ASI09", f"'{label}' has human approval")
    return Decision.approval("ASI09", f"'{label}' requires human approval")
