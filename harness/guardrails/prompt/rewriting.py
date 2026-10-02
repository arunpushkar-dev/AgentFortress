"""Prompt-rewriting validation.

The FTE may DECLARE domain rewrite operations; the Fortress decides whether
rewriting is permitted and which operations are allowed. A rewritten prompt must
be re-validated by the firewall before invocation (require_validation).
"""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.models import PROMPT_REWRITTEN, CheckResult
from harness.guardrails.prompt.request import FirewallRequest

NAME = "prompt_rewriting"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.prompt_rewriting
    if not control.enabled or req.phase != "build":
        return None
    decl = req.fte_prompt.rewriting
    if not decl.enabled:
        return clean(NAME)

    allowed = set(req.policy.allowed_rewrite_operations)
    over = [op for op in decl.allowed_operations if op not in allowed]
    if over:
        return fire(
            NAME,
            control,
            reason=(
                f"FTE requests rewrite operation(s) {over} not permitted by the Fortress "
                f"(allowed: {sorted(allowed)})"
            ),
            event=PROMPT_REWRITTEN,
            requested=decl.allowed_operations,
        )
    return clean(NAME)
