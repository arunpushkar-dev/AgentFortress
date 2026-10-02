"""Prompt Guardrail subsystem - the Fortress-owned Prompt Firewall.

Agent defines behaviour; Fortress defines boundaries. This package is the
Fortress side: it validates and assembles prompts, enforces trust boundaries,
instruction hierarchy, role/context limits, and injection/jailbreak/policy
detection - deterministically and outside the model. The FTE-owned declarations
live in ``harness/fte/prompt_config.py``.

The package ``__init__`` stays intentionally LIGHT (only leaf model/policy
imports) so ``harness.config`` can load the policy without triggering the
``firewall`` -> ``fte`` -> ``config`` import cycle. Import the firewall from its
submodule: ``from harness.guardrails.prompt.firewall import PromptFirewall`` (the
runtime does this after config is fully initialised).
"""

from __future__ import annotations

from typing import Any

from harness.guardrails.prompt.models import (
    ContextComponent,
    PromptFirewallError,
    PromptGuardrailDecision,
    TrustLevel,
    trust_for,
)
from harness.guardrails.prompt.policy_config import (
    ControlConfig,
    PromptPolicyError,
    PromptSecurityPolicy,
)

__all__ = [
    "PromptFirewall",
    "PromptGuardrailDecision",
    "PromptFirewallError",
    "PromptSecurityPolicy",
    "PromptPolicyError",
    "ControlConfig",
    "TrustLevel",
    "ContextComponent",
    "trust_for",
    "classify_messages",
    "locked_hash",
]


def __getattr__(name: str) -> Any:
    # Lazily expose firewall symbols without importing it at package load.
    if name in {"PromptFirewall", "classify_messages", "locked_hash"}:
        from harness.guardrails.prompt import firewall

        return getattr(firewall, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
