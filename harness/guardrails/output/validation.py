"""Response validation + format enforcement (+ a final re-validation pass).

Security-critical: invalid structured output is never released as valid data, and
after any transformation the output is validated again.
"""

from __future__ import annotations

import json
import re

from harness.guardrails.output._common import clean, fire
from harness.guardrails.output.models import (
    FORMAT_VIOLATION,
    SCHEMA_VALIDATION_FAILED,
    PipelineContext,
)

# jinja/handlebars-style leftovers, and <<PLACEHOLDER>> markers.
_PLACEHOLDER = re.compile(r"\{\{.*?\}\}|<<[^>]+>>|\[\[[^\]]+\]\]")


def _expected_format(ctx: PipelineContext) -> str:
    oc = ctx.output_contract
    if oc is not None and getattr(oc, "expected_format", None):
        return oc.expected_format
    return ctx.envelope.content_type


def validate_response(ctx: PipelineContext):
    ctrl = ctx.policy.response_validation
    if not ctrl.enabled:
        return None
    text = ctx.text
    if text is None or str(text).strip() == "":
        return fire("response_validation", ctrl, reason="empty output", event=FORMAT_VIOLATION)
    if len(str(text)) > ctrl.max_output_chars:
        return fire(
            "response_validation",
            ctrl,
            reason=f"output exceeds max_output_chars ({len(str(text))} > {ctrl.max_output_chars})",
            event=FORMAT_VIOLATION,
        )
    if _PLACEHOLDER.search(str(text)):
        return fire(
            "response_validation",
            ctrl,
            reason="output contains unresolved placeholder(s)",
            event=FORMAT_VIOLATION,
        )
    return clean("response_validation")


def _check_schema(parsed, oc, ctrl):
    """Return (ok, reason). Lightweight schema checks (no external jsonschema dep)."""
    required, forbidden = [], []
    if oc is not None:
        required += list(getattr(oc, "required_fields", []) or [])
        forbidden += list(getattr(oc, "forbidden_fields", []) or [])
        schema = getattr(oc, "expected_schema", None) or {}
        required += list(schema.get("required", []) or [])
        forbidden += list(schema.get("forbidden", []) or [])
    if required or forbidden:
        if not isinstance(parsed, dict):
            return False, "structured output must be an object to validate fields"
        for k in required:
            if k not in parsed:
                return False, f"missing mandatory field '{k}'"
        for k in forbidden:
            if k in parsed:
                return False, f"forbidden field '{k}' present"
    return True, ""


def enforce_format(ctx: PipelineContext):
    ctrl = ctx.policy.format_enforcement
    if not ctrl.enabled:
        return None
    fmt = _expected_format(ctx)
    if fmt in ("json", "structured"):
        try:
            ctx.parsed = json.loads(str(ctx.text))
        except (json.JSONDecodeError, TypeError) as exc:
            # Invalid structured output must fail closed - never release as valid.
            r = fire(
                "format_enforcement",
                ctrl,
                reason=f"expected {fmt} but output is not valid JSON: {exc}",
                event=SCHEMA_VALIDATION_FAILED,
            )
            r.effect = "deny"  # structural validity is security-critical
            return r
        ok, reason = _check_schema(ctx.parsed, ctx.output_contract, ctrl)
        if not ok:
            r = fire("format_enforcement", ctrl, reason=reason, event=SCHEMA_VALIDATION_FAILED)
            r.effect = "deny"
            return r
        return clean("format_enforcement")
    # text/markdown/html: safe normalization only (trailing whitespace), never meaning.
    norm = str(ctx.text).rstrip() + "\n" if str(ctx.text) != str(ctx.text).rstrip() else None
    if norm is not None and ctrl.action in ("sanitize", "mask", "redact"):
        return fire(
            "format_enforcement",
            ctrl,
            reason="normalized trailing whitespace",
            event=FORMAT_VIOLATION,
            transform=norm,
        )
    return clean("format_enforcement")


def final_validate(ctx: PipelineContext):
    """Re-validate after transformations (section 19) and assert no sensitive content remains."""
    from harness.guardrails.output.detectors import scan_pii, scan_secrets

    base = validate_response(ctx)
    if base is not None and base.violation:
        return base
    # Defense-in-depth: a transform must not have reintroduced secrets/PII.
    if ctx.policy.secret_detection.enabled and ctx.policy.secret_detection.action != "allow":
        if scan_secrets(str(ctx.text)):
            r = fire(
                "final_validation",
                ctx.policy.secret_detection,
                reason="secret content present after transformation",
                event=SCHEMA_VALIDATION_FAILED,
            )
            r.effect = "deny"
            return r
    if ctx.policy.pii_masking.enabled and ctx.policy.pii_masking.action in ("redact", "deny"):
        if scan_pii(str(ctx.text), ctx.policy.pii_masking.data_types):
            r = fire(
                "final_validation",
                ctx.policy.pii_masking,
                reason="PII present after transformation",
                event=SCHEMA_VALIDATION_FAILED,
            )
            r.effect = "deny"
            return r
    return clean("final_validation")
