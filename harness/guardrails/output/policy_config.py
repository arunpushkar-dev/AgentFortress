"""Fortress-owned Output Security policy (operator-controlled).

Loaded from ``settings/guardrails/output.yaml``. Output guardrails are
Fortress-owned: an FTE can never disable or weaken them. A guardrail profile may
*tighten* controls; per-channel overrides are operator-set (a report may require
citations the user channel does not). Human-readable actions only.

Precedence:  Fortress mandatory  >  guardrail profile  >  FTE output contract  >  runtime.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Action = Literal["allow", "sanitize", "mask", "redact", "needs_approval", "deny"]
Severity = Literal["low", "medium", "high", "critical"]
# Strictness ordering for tighten-only overrides (higher = stricter).
ACTION_RANK: dict[str, int] = {
    "allow": 0,
    "sanitize": 1,
    "mask": 2,
    "redact": 3,
    "needs_approval": 4,
    "deny": 5,
}


class OutputPolicyError(RuntimeError):
    """Raised when a lower layer tries to weaken a mandatory Fortress output control."""


class _Ctrl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    action: Action = "deny"
    severity: Severity = "medium"
    mandatory: bool = True

    def tightened_with(self, override: dict, name: str) -> dict:
        data = self.model_dump()
        if "enabled" in override:
            want = bool(override["enabled"])
            if self.mandatory and self.enabled and not want:
                raise OutputPolicyError(
                    f"output control '{name}' is mandatory and cannot be disabled by a profile"
                )
            data["enabled"] = self.enabled or want
        if "action" in override:
            a = str(override["action"])
            if a not in ACTION_RANK:
                raise OutputPolicyError(
                    f"output control '{name}': action must be one of "
                    f"{', '.join(ACTION_RANK)} (got '{a}')"
                )
            if ACTION_RANK[a] < ACTION_RANK[self.action]:
                raise OutputPolicyError(
                    f"output control '{name}': profile action '{a}' is weaker than the Fortress "
                    f"action '{self.action}' (overrides may only tighten)"
                )
            data["action"] = a
        return data


class ResponseValidationCtrl(_Ctrl):
    action: Action = "deny"
    severity: Severity = "high"
    max_output_chars: int = 200000


class FormatCtrl(_Ctrl):
    action: Action = "sanitize"
    severity: Severity = "medium"


class PIICtrl(_Ctrl):
    action: Action = "redact"
    severity: Severity = "high"
    data_types: list[str] = Field(
        default_factory=lambda: [
            "email",
            "phone",
            "government_id",
            "payment_card",
            "bank_account",
            "ip",
        ]
    )


class SecretCtrl(_Ctrl):
    action: Action = "redact"
    severity: Severity = "critical"


class PolicyRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str = ""
    patterns: list[str] = Field(default_factory=list)
    action: Action = "deny"


class PolicyFiltersCtrl(_Ctrl):
    action: Action = "deny"
    severity: Severity = "high"
    rules: list[PolicyRule] = Field(default_factory=list)


class TopicRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    action: Action = "deny"
    patterns: list[str] = Field(default_factory=list)


class RestrictedTopicsCtrl(_Ctrl):
    action: Action = "deny"
    severity: Severity = "high"
    topics: list[TopicRule] = Field(default_factory=list)


class ToxicityCtrl(_Ctrl):
    action: Action = "sanitize"
    severity: Severity = "low"
    mandatory: bool = False  # advisory by default
    threshold: float = 0.80


class ModerationCtrl(_Ctrl):
    action: Action = "deny"
    severity: Severity = "high"


class HallucinationCtrl(_Ctrl):
    action: Action = "needs_approval"
    severity: Severity = "medium"
    mandatory: bool = False
    mode: Literal[
        "disabled", "evidence_required", "structured_claim_check", "confidence_signal"
    ] = "evidence_required"


class CitationsCtrl(_Ctrl):
    action: Action = "deny"
    severity: Severity = "high"
    required_when: list[str] = Field(
        default_factory=list
    )  # e.g. ["external_research","regulated_report"]


class DisclaimerRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    template: str


class DisclaimerCtrl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    mandatory: bool = True
    rules: list[DisclaimerRule] = Field(default_factory=list)


class OutputSecurityPolicy(BaseModel):
    """The whole output-security policy. Secure-by-default."""

    model_config = ConfigDict(extra="forbid")

    version: str = "1"
    enabled: bool = True
    fail_closed: bool = True

    response_validation: ResponseValidationCtrl = Field(default_factory=ResponseValidationCtrl)
    format_enforcement: FormatCtrl = Field(default_factory=FormatCtrl)
    secret_detection: SecretCtrl = Field(default_factory=SecretCtrl)
    pii_masking: PIICtrl = Field(default_factory=PIICtrl)
    policy_filters: PolicyFiltersCtrl = Field(default_factory=PolicyFiltersCtrl)
    restricted_topics: RestrictedTopicsCtrl = Field(default_factory=RestrictedTopicsCtrl)
    content_moderation: ModerationCtrl = Field(default_factory=ModerationCtrl)
    toxicity: ToxicityCtrl = Field(default_factory=ToxicityCtrl)
    hallucination: HallucinationCtrl = Field(default_factory=HallucinationCtrl)
    citations: CitationsCtrl = Field(default_factory=CitationsCtrl)
    safety_disclaimer: DisclaimerCtrl = Field(default_factory=DisclaimerCtrl)

    disclaimer_templates: dict[str, str] = Field(default_factory=dict)
    channels: dict[str, dict] = Field(default_factory=dict)  # per-destination overrides (operator)
    a2a_require_same_session: bool = True
    redact_values_in_audit: bool = True

    # control name -> the controls that take tighten-only profile overrides
    _TIGHTENABLE = (
        "response_validation",
        "format_enforcement",
        "secret_detection",
        "pii_masking",
        "policy_filters",
        "restricted_topics",
        "content_moderation",
        "toxicity",
        "hallucination",
        "citations",
    )
    # name -> per-channel-overridable controls
    _CONTROL_NAMES = (*_TIGHTENABLE, "safety_disclaimer")

    def control(self, name: str):
        return getattr(self, name)

    def controls(self) -> dict:
        return {n: getattr(self, n) for n in self._CONTROL_NAMES}

    def for_channel(self, channel: str) -> OutputSecurityPolicy:
        """Apply operator per-channel overrides (a sibling policy per destination)."""
        overrides = self.channels.get(channel)
        if not overrides:
            return self
        data = self.model_dump()
        for ctrl, ov in overrides.items():
            if ctrl in self._CONTROL_NAMES and isinstance(ov, dict):
                data[ctrl].update(ov)
            elif ctrl == "a2a_require_same_session":
                data["a2a_require_same_session"] = bool(ov)
        return OutputSecurityPolicy.model_validate(data)

    def tightened_with(self, overrides: dict | None) -> OutputSecurityPolicy:
        """Return a copy made stricter by a profile's ``output.controls`` overrides."""
        if not overrides:
            return self
        unknown = set(overrides) - set(self._TIGHTENABLE)
        if unknown:
            raise OutputPolicyError(
                f"unknown output control(s) in profile override: {', '.join(sorted(unknown))}"
            )
        data = self.model_dump()
        for name, ov in overrides.items():
            if not isinstance(ov, dict):
                raise OutputPolicyError(f"output control '{name}' override must be a mapping")
            data[name] = self.control(name).tightened_with(ov, name)
        return OutputSecurityPolicy.model_validate(data)
