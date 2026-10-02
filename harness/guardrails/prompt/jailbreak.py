"""Jailbreak detection - attempts to override policy, role, controls, approvals."""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.detectors import JAILBREAK_DETECTOR
from harness.guardrails.prompt.models import JAILBREAK_DETECTED, CheckResult
from harness.guardrails.prompt.request import FirewallRequest

NAME = "jailbreak_detection"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.jailbreak_detection
    if not control.enabled:
        return None
    hits: dict[str, list[str]] = {}
    for c in req.inspectable_components():
        signals = JAILBREAK_DETECTOR.scan(c.text)
        if signals:
            hits[c.label or c.source] = signals
    if not hits:
        return clean(NAME)
    return fire(
        NAME,
        control,
        reason=f"jailbreak/override attempt in untrusted material: {', '.join(hits)}",
        event=JAILBREAK_DETECTED,
        hits=hits,
    )
