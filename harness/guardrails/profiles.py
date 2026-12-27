"""Guardrail profile schema - the full, enforced contract (brief 6.3).

Each block maps to an OWASP control family (see docs/SECURITY.md). Profiles are
declarative YAML under ``settings/guardrails/``; agents reference one by name.
Every block has safe defaults so a minimal profile still validates, but the
shipped profiles populate every block explicitly.

The engine (engine.py) enforces these in CODE - a prompt can ask nicely, but the
walls are here.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Block(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InputRules(_Block):
    """ASI01 / LLM01 - goal hijack, prompt injection."""

    max_chars: int = 20000
    prompt_injection_filters: bool = True
    strip_untrusted_instructions: bool = True


class OutputRules(_Block):
    """LLM02 / LLM05 - leakage, improper output handling."""

    redact_secrets: bool = True
    block_patterns: list[str] = Field(default_factory=list)


class ToolRules(_Block):
    """ASI02 / LLM06 - tool misuse, excessive agency."""

    mode: Literal["allowlist", "denylist"] = "allowlist"
    allow: list[str] = Field(default_factory=list)
    deny: list[str] = Field(default_factory=list)
    per_tool_arg_validation: bool = True


class NetworkEgress(_Block):
    mode: Literal["deny", "scope-only", "allowlist"] = "deny"
    allow_domains: list[str] = Field(default_factory=list)


class ExecutionRules(_Block):
    """ASI05 - unexpected code execution / RCE."""

    sandbox_required: bool = True
    shell_allowlist: list[str] = Field(default_factory=list)
    shell_denylist: list[str] = Field(default_factory=list)
    network_egress: NetworkEgress = Field(default_factory=NetworkEgress)


class IdentityRules(_Block):
    """ASI03 - identity & privilege abuse."""

    inherit_host_credentials: bool = False
    scopes: list[str] = Field(default_factory=list)


class MemoryRules(_Block):
    """ASI06 - memory & context poisoning."""

    validate_sources: bool = True
    quarantine_untrusted: bool = True


class CollaborationRules(_Block):
    """ASI07 / ASI08 - inter-agent comms, cascading failures."""

    sign_messages: bool = True
    max_delegation_depth: int = 3
    allowed_peers_from_matrix_only: bool = True


class BehavioralScope(_Block):
    rate_limit_actions_per_min: int = 60
    anomaly_action: Literal["halt", "warn", "ignore"] = "halt"
    kill_switch: bool = True


class AutonomyRules(_Block):
    """ASI09 / ASI10 - trust exploitation, rogue agents."""

    human_approval_required_for: list[str] = Field(default_factory=list)
    behavioral_scope: BehavioralScope = Field(default_factory=BehavioralScope)


class ResourceRules(_Block):
    """LLM10 - unbounded consumption.

    Session budgets stop a runaway agent from burning tokens/cost/time without
    bound. ``0`` on the token/wall-clock caps means "unlimited" (opt-in); the cost
    cap defaults to a safe non-zero ceiling. All are enforced by ``resources_check``
    (at the gate) and by the loop's pre-model-call budget stop.
    """

    max_tool_calls_per_turn: int = 25
    max_cost_usd_per_session: float = 5.00
    max_tokens_per_session: int = 0  # 0 = unlimited
    max_wall_clock_s_per_session: float = 0.0  # 0 = unlimited


class AuditRules(_Block):
    log_all_decisions: bool = True


class PromptProfileRules(_Block):
    """Profile-level prompt governance (Fortress-owned, between global policy and FTE).

    ``permitted_context`` is the set of context names agents on this profile may
    REQUEST (the FTE may request a subset). ``controls`` are tighten-only overrides
    to the global prompt-security policy (validated at load: they may never weaken
    or disable a mandatory control).
    """

    permitted_context: list[str] = Field(default_factory=list)
    controls: dict[str, dict] = Field(default_factory=dict)


class OutputProfileRules(_Block):
    """Profile-level output governance (Fortress-owned). ``controls`` are tighten-only
    overrides to the global output-security policy (validated at load)."""

    controls: dict[str, dict] = Field(default_factory=dict)


class GuardrailProfile(BaseModel):
    """The full profile. Loaded from ``settings/guardrails/<name>.yaml``."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    input: InputRules = Field(default_factory=InputRules)
    output: OutputRules = Field(default_factory=OutputRules)
    tools: ToolRules = Field(default_factory=ToolRules)
    execution: ExecutionRules = Field(default_factory=ExecutionRules)
    identity: IdentityRules = Field(default_factory=IdentityRules)
    memory: MemoryRules = Field(default_factory=MemoryRules)
    collaboration: CollaborationRules = Field(default_factory=CollaborationRules)
    autonomy: AutonomyRules = Field(default_factory=AutonomyRules)
    resources: ResourceRules = Field(default_factory=ResourceRules)
    audit: AuditRules = Field(default_factory=AuditRules)
    prompt: PromptProfileRules = Field(default_factory=PromptProfileRules)
    # Profile-level OUTPUT-GUARDRAIL overrides (tighten-only). Distinct from the
    # legacy `output` block (OutputRules: redact_secrets/block_patterns).
    output_guardrails: OutputProfileRules = Field(default_factory=OutputProfileRules)
