"""Resource check - LLM10 (unbounded consumption).

Caps tool calls per turn. Cost/token caps hook in here too once metrics exist
(Phase 8); the per-turn tool-call cap is enforced now.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import TOOL_CALL, Action, Decision, EvalContext


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != TOOL_CALL:
        return None
    cap = profile.resources.max_tool_calls_per_turn
    if ctx.tool_calls_this_turn >= cap:
        return Decision.deny("LLM10", f"exceeded max_tool_calls_per_turn ({cap})")
    return None  # abstain; the tools_check decides allow/deny otherwise
