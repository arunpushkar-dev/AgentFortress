"""Shared helpers for the prompt checks (keeps each check module tiny)."""

from __future__ import annotations

from harness.guardrails.prompt.models import CheckResult
from harness.guardrails.prompt.policy_config import ControlConfig
from harness.guardrails.types import Effect

# A marker the firewall uses to delimit trusted segments. Untrusted content must
# never contain it (that would be an attempt to forge a segment boundary).
SEGMENT_MARK = "⟦AF::"  # ⟦AF::


def effect_for(action: str) -> Effect:
    """Map a policy action to a decision effect. 'sanitize' resolves to allow
    (the firewall sanitises the component but does not block)."""
    return {
        "deny": "deny",
        "needs_approval": "needs_approval",
        "sanitize": "allow",
        "allow": "allow",
    }[action]


def clean(name: str) -> CheckResult:
    return CheckResult(name=name, effect="allow", fired=False)


def fire(name: str, control: ControlConfig, *, reason: str, event: str, **details) -> CheckResult:
    """Build a fired CheckResult using the control's configured action."""
    return CheckResult(
        name=name,
        effect=effect_for(control.action),
        reason=reason,
        event=event,
        fired=True,
        details={"action": control.action, **details},
    )
