"""Fortress-owned Prompt Security policy (operator-controlled).

Loaded from ``settings/guardrails/prompt.yaml``. This is the MANDATORY baseline:
a guardrail profile may make it *stricter* but never weaker, and an FTE cannot
touch it at all. Human-readable semantics only (``action: deny`` etc.), never
opaque numbers.

Precedence (section 8):  Fortress mandatory  >  guardrail profile  >  FTE  >  session.
Lower layers may tighten, never loosen.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Action = Literal["allow", "sanitize", "needs_approval", "deny"]
# Strictness ordering used to enforce "tighten-only" overrides.
ACTION_RANK: dict[str, int] = {"allow": 0, "sanitize": 1, "needs_approval": 2, "deny": 3}


class PromptPolicyError(RuntimeError):
    """Raised when a lower layer tries to weaken a mandatory Fortress control."""


class ControlConfig(BaseModel):
    """One prompt-security control. ``mandatory`` controls cannot be disabled or
    weakened by any lower layer."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    action: Action = "deny"
    mandatory: bool = True

    def tightened_with(self, override: dict, name: str) -> ControlConfig:
        enabled = self.enabled
        action = self.action
        if "enabled" in override:
            want = bool(override["enabled"])
            if self.mandatory and self.enabled and not want:
                raise PromptPolicyError(
                    f"control '{name}' is mandatory and cannot be disabled by a profile"
                )
            # tighten-only: may enable a disabled control, never disable an enabled one
            enabled = self.enabled or want
        if "action" in override:
            want_a = str(override["action"])
            if want_a not in ACTION_RANK:
                raise PromptPolicyError(f"control '{name}': unknown action '{want_a}'")
            if ACTION_RANK[want_a] < ACTION_RANK[self.action]:
                raise PromptPolicyError(
                    f"control '{name}': profile action '{want_a}' is weaker than the "
                    f"Fortress action '{self.action}' (overrides may only tighten)"
                )
            action = want_a
        return ControlConfig(enabled=enabled, action=action, mandatory=self.mandatory)


class PromptSecurityPolicy(BaseModel):
    """The whole prompt-security policy. Secure-by-default: everything on."""

    model_config = ConfigDict(extra="forbid")

    version: str = "1"
    enabled: bool = True
    fail_closed: bool = True

    hidden_prompt_detection: ControlConfig = Field(default_factory=ControlConfig)
    policy_injection: ControlConfig = Field(default_factory=ControlConfig)
    jailbreak_detection: ControlConfig = Field(default_factory=ControlConfig)
    system_prompt_isolation: ControlConfig = Field(default_factory=ControlConfig)
    instruction_locking: ControlConfig = Field(default_factory=ControlConfig)
    context_boundaries: ControlConfig = Field(default_factory=ControlConfig)
    role_separation: ControlConfig = Field(default_factory=ControlConfig)
    prompt_rewriting: ControlConfig = Field(default_factory=ControlConfig)
    template_validation: ControlConfig = Field(default_factory=ControlConfig)

    # Limits + knobs.
    max_template_chars: int = Field(default=20000, gt=0)
    max_protected_instructions: int = Field(default=50, gt=0)
    # Fortress-permitted superset of rewrite operations; an FTE may request a subset.
    allowed_rewrite_operations: list[str] = Field(
        default_factory=lambda: [
            "normalize_format",
            "summarize",
            "summarize_evidence",
            "structure_as_json",
            "redact",
            "truncate",
        ]
    )
    redact_prompts_in_audit: bool = True

    # Named control attributes, for iteration.
    _CONTROL_NAMES = (
        "hidden_prompt_detection",
        "policy_injection",
        "jailbreak_detection",
        "system_prompt_isolation",
        "instruction_locking",
        "context_boundaries",
        "role_separation",
        "prompt_rewriting",
        "template_validation",
    )

    def control(self, name: str) -> ControlConfig:
        return getattr(self, name)

    def controls(self) -> dict[str, ControlConfig]:
        return {n: getattr(self, n) for n in self._CONTROL_NAMES}

    def tightened_with(self, overrides: dict | None) -> PromptSecurityPolicy:
        """Return a copy made stricter by a profile's ``prompt`` overrides.

        Raises :class:`PromptPolicyError` if an override tries to weaken or disable
        a mandatory control (fail-loud; the config is rejected at load time).
        """
        if not overrides:
            return self
        unknown = set(overrides) - set(self._CONTROL_NAMES)
        if unknown:
            raise PromptPolicyError(
                f"unknown prompt control(s) in profile override: {', '.join(sorted(unknown))}"
            )
        data = self.model_dump()
        for name, ov in overrides.items():
            if not isinstance(ov, dict):
                raise PromptPolicyError(f"control '{name}' override must be a mapping")
            data[name] = self.control(name).tightened_with(ov, name).model_dump()
        return PromptSecurityPolicy.model_validate(data)
