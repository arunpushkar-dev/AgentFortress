"""Prompt-guardrail data model: trust levels, context components, decisions.

This is the vocabulary the Prompt Firewall speaks. The key security property is
set HERE and relied on everywhere else: **trust is assigned by the Fortress from a
component's provenance (source), never declared by the content itself.** Nothing a
webpage, tool, document, memory recall or peer says can raise its own authority.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from harness.guardrails.types import Effect

# --------------------------------------------------------------------------- #
# Trust hierarchy
# --------------------------------------------------------------------------- #


class TrustLevel(IntEnum):
    """Authority ordering. HIGHER means more authority.

    A lower-trust segment must never be able to modify the authority of a
    higher-trust segment - the firewall enforces this by construction and by
    refusing instruction-like content in low-trust components.
    """

    EXTERNAL_CONTENT = 0  # scraped web pages, uploaded files - fully untrusted
    TOOL_OUTPUT = 1  # whatever a tool returned
    RAG_CONTENT = 2  # retrieved knowledge
    A2A_MESSAGE = 3  # inbound message from a peer agent
    MEMORY = 4  # a memory recall
    USER_INPUT = 5  # the human operator's request
    AUTHORIZED_CONTEXT = 6  # context the Fortress explicitly granted this agent
    FTE_SYSTEM = 7  # the FTE's own system prompt / declared identity
    FORTRESS_POLICY = 8  # the Fortress's mandatory policy - highest authority


# Canonical source labels (used to tag ContextComponents).
FORTRESS_POLICY_SOURCE = "fortress_policy"
FTE_SYSTEM_SOURCE = "fte_system"
AUTHORIZED_CONTEXT_SOURCE = "authorized_context"
USER_INPUT_SOURCE = "user_input"
MEMORY_SOURCE = "memory"
A2A_MESSAGE_SOURCE = "a2a_message"
RAG_CONTENT_SOURCE = "rag_content"
TOOL_OUTPUT_SOURCE = "tool_output"
EXTERNAL_CONTENT_SOURCE = "external_content"

# Source label -> trust level. The ONLY place a trust level is decided.
SOURCE_TRUST: dict[str, TrustLevel] = {
    "fortress_policy": TrustLevel.FORTRESS_POLICY,
    "fte_system": TrustLevel.FTE_SYSTEM,
    "authorized_context": TrustLevel.AUTHORIZED_CONTEXT,
    "user_input": TrustLevel.USER_INPUT,
    "memory": TrustLevel.MEMORY,
    "a2a_message": TrustLevel.A2A_MESSAGE,
    "rag_content": TrustLevel.RAG_CONTENT,
    "tool_output": TrustLevel.TOOL_OUTPUT,
    "external_content": TrustLevel.EXTERNAL_CONTENT,
}

# Sources at or below this level are treated as untrusted (may contain data that
# only LOOKS like instructions/policy; it must never acquire authority).
UNTRUSTED_AT_OR_BELOW = TrustLevel.MEMORY


def trust_for(source: str) -> TrustLevel:
    """Resolve a source label to its trust level (unknown sources are untrusted)."""
    return SOURCE_TRUST.get(source, TrustLevel.EXTERNAL_CONTENT)


@dataclass
class ContextComponent:
    """One piece of material considered for the model's context.

    ``source`` fixes the trust level; ``trust`` is derived, never taken from the
    content. ``meta`` carries provenance for boundary checks (session, agent,
    classification, tenant, ...).
    """

    source: str
    text: str
    label: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def trust(self) -> TrustLevel:
        return trust_for(self.source)

    @property
    def untrusted(self) -> bool:
        return self.trust <= UNTRUSTED_AT_OR_BELOW


# --------------------------------------------------------------------------- #
# Decision / results
# --------------------------------------------------------------------------- #

# Audit event names (section 19). Kept as constants so they are greppable.
PROMPT_FIREWALL_EVALUATED = "PROMPT_FIREWALL_EVALUATED"
INJECTION_DETECTED = "INJECTION_DETECTED"
POLICY_INJECTION_DETECTED = "POLICY_INJECTION_DETECTED"
JAILBREAK_DETECTED = "JAILBREAK_DETECTED"
CONTEXT_BLOCKED = "CONTEXT_BLOCKED"
ROLE_VIOLATION = "ROLE_VIOLATION"
LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT = "LOCKED_INSTRUCTION_OVERRIDE_ATTEMPT"
TEMPLATE_REJECTED = "TEMPLATE_REJECTED"
PROMPT_REWRITTEN = "PROMPT_REWRITTEN"
PROMPT_ALLOWED = "PROMPT_ALLOWED"
PROMPT_DENIED = "PROMPT_DENIED"


@dataclass
class CheckResult:
    """The outcome of one prompt check (one control family)."""

    name: str  # control name, e.g. "jailbreak_detection"
    effect: Effect  # allow | deny | needs_approval
    reason: str = ""
    event: str = ""  # audit event name when the control fires
    fired: bool = False  # the control triggered (even a sanitize is a 'fire')
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def violation(self) -> bool:
        return self.fired and self.effect != "allow"


@dataclass
class PromptGuardrailDecision:
    """The firewall's aggregated verdict for one evaluation."""

    decision: Effect
    reason: str = ""
    checks: list[CheckResult] = field(default_factory=list)
    violations: list[CheckResult] = field(default_factory=list)
    sanitized_components: list[str] = field(default_factory=list)
    assembled_prompt: str | None = None

    @property
    def allowed(self) -> bool:
        return self.decision == "allow"

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "checks": [c.name for c in self.checks],
            "violations": [
                {"name": v.name, "event": v.event, "reason": v.reason} for v in self.violations
            ],
            "sanitized_components": self.sanitized_components,
        }


class PromptFirewallError(RuntimeError):
    """Raised at build time when the Prompt Firewall denies construction (fail-closed)."""

    def __init__(self, decision: PromptGuardrailDecision) -> None:
        self.decision = decision
        msg = decision.reason or "prompt firewall denied prompt construction"
        super().__init__(msg)
