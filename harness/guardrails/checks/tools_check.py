"""Tool-call check - ASI02 (tool misuse) / LLM06 (excessive agency).

Enforces, in order (deny always wins over allow):
  1. profile deny-list          -> deny
  2. per-FTE grant (least agency) -> deny if the tool isn't granted to this FTE
  3. allowlist mode + not allowed -> deny
Otherwise allow.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import TOOL_CALL, Action, Decision, EvalContext


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != TOOL_CALL:
        return None
    tool = action.tool or ""
    rules = profile.tools

    # 1. Deny-list wins unconditionally.
    if tool in rules.deny:
        return Decision.deny("ASI02", f"tool '{tool}' is on the profile deny-list")

    # 2. Least agency: the FTE must have been granted this tool.
    if ctx.fte_tool_grants is not None and tool not in ctx.fte_tool_grants:
        return Decision.deny("ASI02", f"tool '{tool}' is not in this FTE's grant list")

    # 3. Allow-list mode: only listed tools may run.
    if rules.mode == "allowlist" and tool not in rules.allow:
        return Decision.deny("ASI02", f"tool '{tool}' is not on the profile allow-list")

    return Decision.allow("ASI02", f"tool '{tool}' permitted")
