"""Declarative policy filters + restricted-topic blocking.

Patterns live in configuration (settings/guardrails/output.yaml), never hardcoded
in the generic harness, so tenant-specific policy stays out of harness/ code.
"""

from __future__ import annotations

import re

from harness.guardrails.output._common import clean, effect_for
from harness.guardrails.output.models import (
    POLICY_VIOLATION,
    RESTRICTED_TOPIC_DETECTED,
    OutputCheckResult,
    PipelineContext,
)
from harness.guardrails.output.policy_config import ACTION_RANK

_REDACTION = "[REDACTED:policy]"


def _strictest(actions: list[str]) -> str:
    return max(actions, key=lambda a: ACTION_RANK.get(a, 0)) if actions else "allow"


def policy_filters(ctx: PipelineContext):
    ctrl = ctx.policy.policy_filters
    if not ctrl.enabled or not ctrl.rules:
        return None
    matched: list = []
    text = str(ctx.text)
    new_text = text
    for rule in ctrl.rules:
        hit = False
        for pat in rule.patterns:
            if re.search(pat, text, re.IGNORECASE):
                hit = True
                if rule.action in ("sanitize", "mask", "redact"):
                    new_text = re.sub(pat, _REDACTION, new_text, flags=re.IGNORECASE)
        if hit:
            matched.append(rule)
    if not matched:
        return clean("policy_filters")
    action = _strictest([r.action for r in matched])
    res = OutputCheckResult(
        name="policy_filters",
        effect=effect_for(action),
        fired=True,
        reason=f"output matches policy rule(s): {', '.join(r.id for r in matched)}",
        event=POLICY_VIOLATION,
        severity=ctrl.severity,
        details={"action": action, "rules": [r.id for r in matched]},
    )
    if action in ("sanitize", "mask", "redact") and new_text != text:
        res.transform = new_text
    return res


def restricted_topics(ctx: PipelineContext):
    ctrl = ctx.policy.restricted_topics
    if not ctrl.enabled or not ctrl.topics:
        return None
    text = str(ctx.text)
    matched = []
    for topic in ctrl.topics:
        if any(re.search(p, text, re.IGNORECASE) for p in topic.patterns):
            matched.append(topic)
    if not matched:
        return clean("restricted_topics")
    action = _strictest([t.action for t in matched])
    return OutputCheckResult(
        name="restricted_topics",
        effect=effect_for(action),
        fired=True,
        reason=f"restricted topic(s) detected: {', '.join(t.id for t in matched)}",
        event=RESTRICTED_TOPIC_DETECTED,
        severity=ctrl.severity,
        details={"action": action, "topics": [t.id for t in matched]},
    )
