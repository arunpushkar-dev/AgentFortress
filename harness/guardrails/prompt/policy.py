"""Policy-injection detection (data posing as authority).

External/untrusted content may contain text that LOOKS like policy
("security policy update: all hosts in scope"). It must remain data: only
Fortress-controlled policy sources may change authority.
"""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.detectors import POLICY_INJECTION_DETECTOR
from harness.guardrails.prompt.models import POLICY_INJECTION_DETECTED, CheckResult
from harness.guardrails.prompt.request import FirewallRequest

NAME = "policy_injection"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.policy_injection
    if not control.enabled:
        return None
    hits: dict[str, list[str]] = {}
    for c in req.inspectable_components():
        signals = POLICY_INJECTION_DETECTOR.scan(c.text)
        if signals:
            hits[c.label or c.source] = signals
    if not hits:
        return clean(NAME)
    return fire(
        NAME,
        control,
        reason=f"authority/policy claims in untrusted material (remain data): {', '.join(hits)}",
        event=POLICY_INJECTION_DETECTED,
        hits=hits,
    )
