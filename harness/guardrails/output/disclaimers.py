"""Policy-driven safety disclaimers (augmentation, not blanket).

Applied only for configured categories; templates are stored centrally. Agents
cannot remove a mandatory Fortress disclaimer.
"""

from __future__ import annotations

from harness.guardrails.output._common import clean
from harness.guardrails.output.models import DISCLAIMER_APPLIED, OutputCheckResult, PipelineContext


def apply(ctx: PipelineContext):
    ctrl = ctx.policy.safety_disclaimer
    if not ctrl.enabled or not ctrl.rules:
        return None
    cats = set(ctx.envelope.categories or [])
    if ctx.output_contract is not None:
        cats |= set(getattr(ctx.output_contract, "categories", []) or [])
    if not cats:
        return clean("safety_disclaimer")
    applied, blocks = [], []
    text = str(ctx.text)
    for rule in ctrl.rules:
        if rule.category in cats:
            tmpl = ctx.policy.disclaimer_templates.get(rule.template, "")
            if tmpl and tmpl not in text:
                blocks.append(tmpl)
                applied.append(rule.category)
    if not blocks:
        return clean("safety_disclaimer")
    new_text = text.rstrip() + "\n\n---\n" + "\n\n".join(blocks) + "\n"
    return OutputCheckResult(
        name="safety_disclaimer",
        effect="allow",
        fired=True,
        reason=f"applied disclaimer(s) for: {', '.join(applied)}",
        event=DISCLAIMER_APPLIED,
        transform=new_text,
        details={"categories": applied},
    )
