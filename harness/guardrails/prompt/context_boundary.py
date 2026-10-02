"""Context boundary enforcement (multi-tenant safe by design).

Build phase: the FTE may only REQUEST context the guardrail profile permits.
Turn phase: every component must be authorized for THIS agent + session; cross-
session and cross-agent material is blocked. The FTE requests; the Fortress grants.
"""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.models import (
    AUTHORIZED_CONTEXT_SOURCE,
    CONTEXT_BLOCKED,
    CheckResult,
)
from harness.guardrails.prompt.request import FirewallRequest

NAME = "context_boundaries"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.context_boundaries
    if not control.enabled:
        return None
    permitted = set(req.permitted_context)

    if req.phase == "build":
        requested = list(req.fte_prompt.context.request)
        over = [c for c in requested if c not in permitted]
        if over:
            return fire(
                NAME,
                control,
                reason=(
                    f"FTE requests context {over} not permitted by guardrail profile "
                    f"'{req.profile.name}' (permitted: {sorted(permitted) or 'none'})"
                ),
                event=CONTEXT_BLOCKED,
                requested=requested,
                permitted=sorted(permitted),
            )
        return clean(NAME)

    # turn phase: validate provenance of each component.
    for c in req.components:
        meta = c.meta or {}
        sid = meta.get("session_id")
        if sid and req.session_id and sid != req.session_id:
            return fire(
                NAME,
                control,
                reason=f"cross-session context blocked ({c.label or c.source})",
                event=CONTEXT_BLOCKED,
                component=c.label or c.source,
            )
        agent = meta.get("agent")
        if agent and req.fte_role and agent != req.fte_role:
            return fire(
                NAME,
                control,
                reason=f"cross-agent context blocked ({c.label or c.source})",
                event=CONTEXT_BLOCKED,
                component=c.label or c.source,
            )
        if (
            c.source == AUTHORIZED_CONTEXT_SOURCE
            and c.label
            and permitted
            and c.label not in permitted
        ):
            return fire(
                NAME,
                control,
                reason=f"unauthorized context '{c.label}' blocked",
                event=CONTEXT_BLOCKED,
                component=c.label,
            )
    return clean(NAME)
