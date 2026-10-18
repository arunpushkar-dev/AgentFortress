"""Evidence-based hallucination checks + citation validation.

These are evidence-based heuristics, not perfect hallucination detection. They
compare claims/citations against the evidence actually available to the agent
(tool observations, memory recalls, provenance) - no external LLM calls.
"""

from __future__ import annotations

import re

from harness.guardrails.output._common import clean, fire
from harness.guardrails.output.models import (
    CITATION_VALIDATION_FAILED,
    HALLUCINATION_CHECK_FAILED,
    PipelineContext,
)

_CITATION = re.compile(r"\[([A-Za-z0-9_:\-\.]{1,40})\]")


def _citations_required(ctx: PipelineContext) -> bool:
    env = ctx.envelope
    ctrl = ctx.policy.citations
    if env.citations_expected:
        return True
    if ctx.output_contract is not None and getattr(
        ctx.output_contract, "citations_expected", False
    ):
        return True
    return bool(set(ctrl.required_when) & set(env.categories or []))


def hallucination(ctx: PipelineContext):
    ctrl = ctx.policy.hallucination
    if not ctrl.enabled or ctrl.mode == "disabled":
        return None
    # Only engage where evidence is expected, to avoid false positives on chat.
    if not _citations_required(ctx):
        return clean("hallucination")
    if ctx.evidence.strip():
        return clean("hallucination")  # the agent had evidence available
    return fire(
        "hallucination",
        ctrl,
        reason="evidence-expected output produced with no supporting evidence available",
        event=HALLUCINATION_CHECK_FAILED,
        mode=ctrl.mode,
    )


def citations(ctx: PipelineContext):
    ctrl = ctx.policy.citations
    if not ctrl.enabled:
        return None
    required = _citations_required(ctx)
    markers = _CITATION.findall(str(ctx.text))
    if required and not markers:
        return fire(
            "citations",
            ctrl,
            reason="citations required for this output but none are present",
            event=CITATION_VALIDATION_FAILED,
        )
    # Validate each citation resolves to real provenance/evidence (not fabricated).
    fabricated = []
    for mk in markers:
        in_prov = mk in ctx.provenance_ids
        in_evidence = bool(ctx.evidence) and mk.lower() in ctx.evidence.lower()
        if not (in_prov or in_evidence):
            fabricated.append(mk)
    if fabricated and (required or ctx.provenance_ids):
        return fire(
            "citations",
            ctrl,
            reason=f"fabricated/unresolved citation(s): {', '.join(sorted(set(fabricated)))}",
            event=CITATION_VALIDATION_FAILED,
            fabricated=sorted(set(fabricated)),
        )
    return clean("citations")
