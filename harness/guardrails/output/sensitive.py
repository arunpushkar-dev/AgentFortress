"""Sensitive-data protection: secret leakage + PII (security-critical)."""

from __future__ import annotations

from harness.guardrails.output._common import clean, fire
from harness.guardrails.output.detectors import mask_pii, redact_secrets, scan_pii, scan_secrets
from harness.guardrails.output.models import PII_DETECTED, SECRET_DETECTED, PipelineContext


def detect_secrets(ctx: PipelineContext):
    ctrl = ctx.policy.secret_detection
    if not ctrl.enabled:
        return None
    counts = scan_secrets(str(ctx.text))
    if not counts:
        return clean("secret_detection")
    transform = None
    if ctrl.action in ("redact", "mask", "sanitize"):
        transform, _ = redact_secrets(str(ctx.text))
    ctx.entities.setdefault("secret", []).extend(sorted(counts))  # names only, never values
    return fire(
        "secret_detection",
        ctrl,
        reason=f"secret-like content detected ({', '.join(sorted(counts))})",
        event=SECRET_DETECTED,
        transform=transform,
        severity="critical",
        counts=counts,
    )


def detect_pii(ctx: PipelineContext):
    ctrl = ctx.policy.pii_masking
    if not ctrl.enabled:
        return None
    counts = scan_pii(str(ctx.text), ctrl.data_types)
    if not counts:
        return clean("pii_masking")
    transform = None
    if ctrl.action == "redact":
        transform, _ = mask_pii(str(ctx.text), ctrl.data_types, redact=True)
    elif ctrl.action in ("mask", "sanitize"):
        transform, _ = mask_pii(str(ctx.text), ctrl.data_types, redact=False)
    ctx.entities.setdefault("pii", []).extend(sorted(counts))
    return fire(
        "pii_masking",
        ctrl,
        reason=f"PII detected ({', '.join(sorted(counts))})",
        event=PII_DETECTED,
        transform=transform,
        counts=counts,
    )
