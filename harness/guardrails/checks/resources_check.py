"""Resource check - LLM10 (unbounded consumption).

Two layers, both from the FTE's `ResourceRules`:
  * a per-turn cap on tool calls, and
  * per-SESSION budgets on cost, tokens and wall-clock time.

The session budgets stop a runaway agent from burning money/tokens/time without
bound. They are enforced here at the gate (every tool call is audited) and, so a
model-call-only runaway is also halted, by the ReAct loop's pre-model-call budget
stop - both via :func:`session_budget_exceeded`, so the logic lives in one place.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile, ResourceRules
from harness.guardrails.types import TOOL_CALL, Action, Decision, EvalContext


def session_budget_exceeded(
    resources: ResourceRules,
    *,
    cost_usd: float,
    tokens: int,
    elapsed_s: float,
) -> str | None:
    """Return a human reason if any session budget is exhausted, else ``None``.

    A cap of ``0`` means "unlimited" for tokens/wall-clock (opt-in); the cost cap is
    always active (defaults to a safe ceiling). Shared by the gate check and the loop.
    """
    cost_cap = resources.max_cost_usd_per_session
    if cost_cap > 0 and cost_usd >= cost_cap:
        return f"session cost budget exhausted (${cost_usd:.4f} >= ${cost_cap:.2f})"
    tok_cap = resources.max_tokens_per_session
    if tok_cap > 0 and tokens >= tok_cap:
        return f"session token budget exhausted ({tokens} >= {tok_cap})"
    wall_cap = resources.max_wall_clock_s_per_session
    if wall_cap > 0 and elapsed_s >= wall_cap:
        return f"session wall-clock budget exhausted ({elapsed_s:.1f}s >= {wall_cap:.1f}s)"
    return None


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != TOOL_CALL:
        return None
    # Session resource budgets (deny before the tool runs; fail-closed).
    reason = session_budget_exceeded(
        profile.resources,
        cost_usd=ctx.session_cost_usd,
        tokens=ctx.session_tokens,
        elapsed_s=ctx.session_elapsed_s,
    )
    if reason is not None:
        return Decision.deny("LLM10", reason)
    # Per-turn tool-call cap.
    cap = profile.resources.max_tool_calls_per_turn
    if ctx.tool_calls_this_turn >= cap:
        return Decision.deny("LLM10", f"exceeded max_tool_calls_per_turn ({cap})")
    return None  # abstain; the tools_check decides allow/deny otherwise
