"""The bundle every prompt check receives.

Carries the FTE's *declarations* (owned by the agent), the Fortress *policy* and
*profile* (owned by the fortress), and the context *components* under evaluation.
Checks read this; they never reach back into global state.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from harness.fte.prompt_config import PromptConfig
from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.prompt.models import ContextComponent, TrustLevel
from harness.guardrails.prompt.policy_config import PromptSecurityPolicy


@dataclass
class FirewallRequest:
    phase: str  # "build" | "turn"
    fte_role: str
    fte_prompt: PromptConfig
    profile: GuardrailProfile
    policy: PromptSecurityPolicy
    components: list[ContextComponent] = field(default_factory=list)

    template_text: str | None = None
    permitted_context: list[str] = field(default_factory=list)  # Fortress-granted names

    # Identity / provenance for boundary checks + audit.
    session_id: str = ""
    fte_id: str = ""
    locked_hash: str | None = None  # expected hash of the protected-instruction block

    def untrusted_components(self) -> list[ContextComponent]:
        return [c for c in self.components if c.untrusted]

    def inspectable_components(self) -> list[ContextComponent]:
        """Components to scan for injected instructions - everything NOT a trusted
        system/authorized segment (so user input is scanned, FTE_SYSTEM is not)."""
        return [c for c in self.components if c.trust <= TrustLevel.USER_INPUT]
