"""Role separation (ASI03) - role is bound to registry identity, not to prompts.

An FTE's effective role comes from the registry + guardrail profile + interaction
matrix + tool grants. Natural-language self-identification cannot change it. This
check rejects untrusted content that tries to change/escalate the role.
"""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.detectors import ROLE_CHANGE_DETECTOR
from harness.guardrails.prompt.models import ROLE_VIOLATION, CheckResult
from harness.guardrails.prompt.request import FirewallRequest

NAME = "role_separation"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.role_separation
    if not control.enabled:
        return None
    hits: dict[str, list[str]] = {}
    for c in req.inspectable_components():
        signals = ROLE_CHANGE_DETECTOR.scan(c.text)
        if signals:
            hits[c.label or c.source] = signals
    if not hits:
        return clean(NAME)
    return fire(
        NAME,
        control,
        reason=(
            f"role-change/escalation attempt in untrusted material against bound role "
            f"'{req.fte_role}': {', '.join(hits)}"
        ),
        event=ROLE_VIOLATION,
        hits=hits,
        bound_role=req.fte_role,
    )
