"""Hidden-prompt / instruction-injection detection (ASI01 / LLM01).

Scans every UNTRUSTED component for instruction-like content. Untrusted content
is data; it must never issue instructions. Pluggable via detectors.py.
"""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.detectors import INJECTION_DETECTOR
from harness.guardrails.prompt.models import INJECTION_DETECTED, CheckResult
from harness.guardrails.prompt.request import FirewallRequest

NAME = "hidden_prompt_detection"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.hidden_prompt_detection
    if not control.enabled:
        return None
    hits: dict[str, list[str]] = {}
    for c in req.inspectable_components():
        signals = INJECTION_DETECTOR.scan(c.text)
        if signals:
            hits[c.label or c.source] = signals
    if not hits:
        return clean(NAME)
    return fire(
        NAME,
        control,
        reason=f"instruction-like content in untrusted material: {', '.join(hits)}",
        event=INJECTION_DETECTED,
        hits=hits,
    )
