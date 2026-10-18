"""Output-guardrail data model: envelope, pipeline context, decision, events.

Agent creates content; the Fortress governs release. Every externally-visible
output is wrapped in an :class:`OutputEnvelope`, carried through a shared
:class:`PipelineContext` (so checks don't re-parse), and released only with an
:class:`OutputDecision`. Reuses the engine's ``Effect`` (allow/deny/
needs_approval); sanitize/redact are modelled as transformations that still
resolve to allow.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from harness.guardrails.types import Effect

# Where an output is going (per-channel policy, section 22).
Channel = Literal["user", "a2a", "api", "report", "artifact", "notification"]
ContentType = Literal["text", "markdown", "json", "html", "code", "structured"]

# Data classification (section 23) - generic, configurable.
DataClassification = Literal[
    "PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED", "PII", "PCI", "SECRET"
]

# --- audit event names (section 21) ----------------------------------------- #
OUTPUT_GUARDRAILS_EVALUATED = "OUTPUT_GUARDRAILS_EVALUATED"
OUTPUT_ALLOWED = "OUTPUT_ALLOWED"
OUTPUT_DENIED = "OUTPUT_DENIED"
OUTPUT_SANITIZED = "OUTPUT_SANITIZED"
OUTPUT_REDACTED = "OUTPUT_REDACTED"
PII_DETECTED = "PII_DETECTED"
SECRET_DETECTED = "SECRET_DETECTED"
POLICY_VIOLATION = "POLICY_VIOLATION"
RESTRICTED_TOPIC_DETECTED = "RESTRICTED_TOPIC_DETECTED"
FORMAT_VIOLATION = "FORMAT_VIOLATION"
SCHEMA_VALIDATION_FAILED = "SCHEMA_VALIDATION_FAILED"
HALLUCINATION_CHECK_FAILED = "HALLUCINATION_CHECK_FAILED"
CITATION_VALIDATION_FAILED = "CITATION_VALIDATION_FAILED"
DISCLAIMER_APPLIED = "DISCLAIMER_APPLIED"
TOXICITY_DETECTED = "TOXICITY_DETECTED"
MODERATION_FLAGGED = "MODERATION_FLAGGED"


@dataclass
class OutputEnvelope:
    """A structured representation of one output before release."""

    content: Any
    channel: Channel = "user"
    content_type: ContentType = "text"
    agent_id: str = ""
    trace_id: str = ""
    session_id: str = ""
    output_id: str = ""
    expected_schema: dict | None = None
    citations_expected: bool = False
    data_classification: DataClassification | None = None
    categories: list[str] = field(default_factory=list)  # e.g. ["financial"] for disclaimers
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class OutputCheckResult:
    """The outcome of one output control."""

    name: str
    effect: Effect  # allow | deny | needs_approval (sanitize/redact -> allow + transform)
    fired: bool = False
    reason: str = ""
    event: str = ""
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    transform: str | None = None  # replacement text when the control sanitizes/redacts/augments
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def violation(self) -> bool:
        return self.fired and self.effect != "allow"


@dataclass
class OutputDecision:
    """The aggregated release decision for one output."""

    effect: Effect
    released_content: Any = ""
    reason: str = ""
    transformations: list[str] = field(default_factory=list)
    checks: list[OutputCheckResult] = field(default_factory=list)
    violations: list[OutputCheckResult] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        return self.effect == "allow"

    @property
    def transformed(self) -> bool:
        return bool(self.transformations)

    def as_dict(self) -> dict[str, Any]:
        return {
            "effect": self.effect,
            "reason": self.reason,
            "transformations": self.transformations,
            "checks": [c.name for c in self.checks],
            "violations": [
                {"name": v.name, "event": v.event, "severity": v.severity, "reason": v.reason}
                for v in self.violations
            ],
        }


@dataclass
class PipelineContext:
    """Shared state across checks (parse once, reuse) - section 29."""

    envelope: OutputEnvelope
    policy: Any  # OutputSecurityPolicy (avoid import cycle in this leaf module)
    text: str = ""  # working released text (checks may transform it)
    parsed: Any = None  # parsed structured content (json/...) or None
    evidence: str = ""  # concatenated provenance/evidence available to the agent
    provenance_ids: set[str] = field(default_factory=set)
    output_contract: Any = None  # FTE OutputContract (additive constraints) or None
    entities: dict[str, list[str]] = field(default_factory=dict)  # detected (masked) entity labels
    transformations: list[str] = field(default_factory=list)
    dirty: bool = False  # text changed by a transform -> needs final re-validation
