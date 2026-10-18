"""Shared helpers for output checks."""

from __future__ import annotations

from harness.guardrails.output.models import OutputCheckResult
from harness.guardrails.types import Effect


def effect_for(action: str) -> Effect:
    """Map a config action to a decision effect (sanitize/mask/redact -> allow+transform)."""
    if action == "deny":
        return "deny"
    if action == "needs_approval":
        return "needs_approval"
    return "allow"


def clean(name: str) -> OutputCheckResult:
    return OutputCheckResult(name=name, effect="allow", fired=False)


def fire(
    name, ctrl, *, reason, event, transform=None, severity=None, **details
) -> OutputCheckResult:
    return OutputCheckResult(
        name=name,
        effect=effect_for(ctrl.action),
        fired=True,
        reason=reason,
        event=event,
        severity=severity or getattr(ctrl, "severity", "medium"),
        transform=transform,
        details={"action": ctrl.action, **details},
    )
