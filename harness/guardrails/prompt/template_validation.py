"""Prompt template validation (build phase).

The FTE owns its template; the Fortress validates it: size, placeholder names
restricted to permitted context + known FTE vars, no privileged/system
placeholders, no unresolved/unknown variables. Rejected fail-closed with a
precise administrator message.
"""

from __future__ import annotations

import re

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.models import TEMPLATE_REJECTED, CheckResult
from harness.guardrails.prompt.request import FirewallRequest

NAME = "template_validation"

# Simple, explicit placeholder syntax: {name}
_PLACEHOLDER = re.compile(r"\{([a-zA-Z0-9_]+)\}")
# Variables the FTE may always reference (its own identity material).
_KNOWN_FTE_VARS = {"role", "purpose", "intent"}
# Placeholders that would try to pull privileged/system material - always rejected.
_PRIVILEGED = {
    "fortress_policy",
    "system",
    "system_prompt",
    "api_key",
    "apikey",
    "secret",
    "secrets",
    "credentials",
    "password",
    "token",
    "env",
}


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.template_validation
    if not control.enabled or req.phase != "build":
        return None
    text = req.template_text
    if text is None:
        return clean(NAME)

    if len(text) > req.policy.max_template_chars:
        return fire(
            NAME,
            control,
            reason=f"template exceeds max_template_chars ({len(text)} > {req.policy.max_template_chars})",
            event=TEMPLATE_REJECTED,
        )

    permitted = set(req.permitted_context) | set(req.fte_prompt.context.request) | _KNOWN_FTE_VARS
    for var in _PLACEHOLDER.findall(text):
        if var in _PRIVILEGED:
            return fire(
                NAME,
                control,
                reason=(
                    f'template references privileged placeholder "{var}", which an FTE '
                    f"template may never use"
                ),
                event=TEMPLATE_REJECTED,
                variable=var,
            )
        if var not in permitted:
            return fire(
                NAME,
                control,
                reason=(
                    f'template references context "{var}" which is not permitted by guardrail '
                    f'profile "{req.profile.name}" (permitted: {sorted(permitted)})'
                ),
                event=TEMPLATE_REJECTED,
                variable=var,
            )
    return clean(NAME)
