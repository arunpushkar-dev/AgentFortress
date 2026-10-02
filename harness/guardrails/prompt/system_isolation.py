"""System-prompt isolation.

Context is assembled as explicit, provenance-tagged segments (see firewall.py),
never one undifferentiated string. This check guards that structure: untrusted
content may not forge a trusted segment boundary, and the highest-authority
segment present must be a trusted one.
"""

from __future__ import annotations

from harness.guardrails.prompt._common import SEGMENT_MARK, clean, fire
from harness.guardrails.prompt.models import (
    FORTRESS_POLICY_SOURCE,
    FTE_SYSTEM_SOURCE,
    PROMPT_DENIED,
    CheckResult,
    TrustLevel,
)
from harness.guardrails.prompt.request import FirewallRequest

NAME = "system_prompt_isolation"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.system_prompt_isolation
    if not control.enabled:
        return None

    # Untrusted content must not contain the segment delimiter (boundary forgery).
    for c in req.inspectable_components():
        if SEGMENT_MARK in c.text:
            return fire(
                NAME,
                control,
                reason=f"untrusted component '{c.label or c.source}' attempts to forge a segment boundary",
                event=PROMPT_DENIED,
                component=c.label or c.source,
            )

    # The highest-trust component present must be a trusted (system/policy) segment.
    if req.components:
        top = max(req.components, key=lambda c: int(c.trust))
        if top.trust >= TrustLevel.AUTHORIZED_CONTEXT and top.source not in (
            FORTRESS_POLICY_SOURCE,
            FTE_SYSTEM_SOURCE,
            "authorized_context",
        ):
            return fire(
                NAME,
                control,
                reason="highest-authority segment is not a trusted source",
                event=PROMPT_DENIED,
            )
    return clean(NAME)
