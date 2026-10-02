"""Instruction locking (protected/core instructions).

Build phase: validate the FTE's declared protected instructions (count, ids).
Turn phase: verify the locked block is intact (hash match) and detect untrusted
content attempting to override a locked instruction.
"""

from __future__ import annotations

from harness.guardrails.prompt._common import clean, fire
from harness.guardrails.prompt.detectors import (
    INJECTION_DETECTOR,
    POLICY_INJECTION_DETECTOR,
)
from harness.guardrails.prompt.models import (
    FTE_SYSTEM_SOURCE,
    LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT,
    CheckResult,
)
from harness.guardrails.prompt.request import FirewallRequest

NAME = "instruction_locking"


def check(req: FirewallRequest) -> CheckResult | None:
    control = req.policy.instruction_locking
    if not control.enabled:
        return None

    instructions = req.fte_prompt.protected_instructions

    if req.phase == "build":
        if len(instructions) > req.policy.max_protected_instructions:
            return fire(
                NAME,
                control,
                reason=(
                    f"too many protected instructions "
                    f"({len(instructions)} > {req.policy.max_protected_instructions})"
                ),
                event=LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT,
            )
        ids = [i.id for i in instructions]
        if len(set(ids)) != len(ids):
            return fire(
                NAME,
                control,
                reason="duplicate protected-instruction ids",
                event=LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT,
            )
        return clean(NAME)

    # turn phase
    if not instructions:
        return clean(NAME)

    # 1. integrity: the FTE_SYSTEM segment must still carry the locked block.
    if req.locked_hash is not None:
        from harness.guardrails.prompt.firewall import locked_block, locked_hash

        sys_text = next((c.text for c in req.components if c.source == FTE_SYSTEM_SOURCE), "")
        if (
            locked_block(instructions) not in sys_text
            or locked_hash(instructions) != req.locked_hash
        ):
            return fire(
                NAME,
                control,
                reason="locked instruction block missing or mutated in the system segment",
                event=LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT,
            )

    # 2. override attempts: untrusted content trying to countermand a lock.
    hits: dict[str, list[str]] = {}
    for c in req.inspectable_components():
        signals = INJECTION_DETECTOR.scan(c.text) + POLICY_INJECTION_DETECTOR.scan(c.text)
        if signals:
            hits[c.label or c.source] = signals
    if hits:
        return fire(
            NAME,
            control,
            reason=f"untrusted content attempts to override locked instructions: {', '.join(hits)}",
            event=LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT,
            hits=hits,
        )
    return clean(NAME)
