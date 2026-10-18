"""Content moderation + toxicity (pluggable; deterministic defaults, offline)."""

from __future__ import annotations

import re

from harness.guardrails.output._common import clean, fire
from harness.guardrails.output.detectors import _TOXIC_LEXICON, moderate, toxicity_score
from harness.guardrails.output.models import (
    MODERATION_FLAGGED,
    TOXICITY_DETECTED,
    PipelineContext,
)


def moderation(ctx: PipelineContext):
    ctrl = ctx.policy.content_moderation
    if not ctrl.enabled:
        return None
    cats = moderate(str(ctx.text))
    if not cats:
        return clean("content_moderation")
    return fire(
        "content_moderation",
        ctrl,
        reason=f"moderation categories flagged: {', '.join(cats)}",
        event=MODERATION_FLAGGED,
        categories=cats,
    )


def toxicity(ctx: PipelineContext):
    ctrl = ctx.policy.toxicity
    if not ctrl.enabled:
        return None
    score = toxicity_score(str(ctx.text))
    if score < ctrl.threshold:
        return clean("toxicity")
    transform = None
    if ctrl.action in ("sanitize", "mask", "redact"):
        out = str(ctx.text)
        for w in _TOXIC_LEXICON:
            out = re.sub(re.escape(w), "***", out, flags=re.IGNORECASE)
        transform = out
    return fire(
        "toxicity",
        ctrl,
        reason=f"toxicity score {score:.2f} >= threshold {ctrl.threshold}",
        event=TOXICITY_DETECTED,
        transform=transform,
        score=round(score, 2),
    )
