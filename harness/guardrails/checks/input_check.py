"""Input check - ASI01 (goal hijack) / LLM01 (prompt injection) / LLM10 (size).

Phase 4 enforces the hard input limit (max_chars) as a deny. Injection-pattern
*stripping* is a content transform applied by the context layer (sanitize.py)
rather than an allow/deny gate, but a profile can also treat a detected injection
as an approval-gated event via meta.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import INPUT, Action, Decision, EvalContext


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != INPUT:
        return None
    text = action.text or ""
    if len(text) > profile.input.max_chars:
        return Decision.deny("LLM10", f"input exceeds max_chars ({profile.input.max_chars})")
    return Decision.allow("ASI01", "input within limits")
