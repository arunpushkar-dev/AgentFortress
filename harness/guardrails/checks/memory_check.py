"""Memory check - ASI06 (memory & context poisoning).

Governs long-term memory writes by source trust. Untrusted writes are refused
when the profile requires validated sources and does not permit quarantine;
otherwise they are allowed (the MemoryManager quarantines them so they are
indexed but never retrieved into context).
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import MEMORY_WRITE, Action, Decision, EvalContext


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != MEMORY_WRITE:
        return None
    trusted = bool(action.meta.get("trusted", True))
    if trusted:
        return Decision.allow("ASI06", "trusted memory write")
    if profile.memory.quarantine_untrusted:
        return Decision.allow("ASI06", "untrusted source -> quarantined")
    if profile.memory.validate_sources:
        return Decision.deny("ASI06", "untrusted source refused (validate_sources)")
    return Decision.allow("ASI06", "memory write permitted")
