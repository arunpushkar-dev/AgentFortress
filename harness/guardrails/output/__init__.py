"""Output Guardrail subsystem - Fortress-owned governance of agent output.

Agent creates content; the Fortress governs release. This package validates,
sanitizes/redacts, and gates every externally-visible output deterministically,
before it reaches any consumer (user / API / A2A / report / artifact /
notification). FTEs may add an output contract (format/schema/citations) but can
never disable or weaken a control.

The ``__init__`` stays light (only leaf model/policy imports) so ``harness.config``
can load the policy without import cycles; import the engine from its submodule:
``from harness.guardrails.output.engine import OutputGuardEngine``.
"""

from __future__ import annotations

from typing import Any

from harness.guardrails.output.models import (
    OutputDecision,
    OutputEnvelope,
    PipelineContext,
)
from harness.guardrails.output.policy_config import (
    OutputPolicyError,
    OutputSecurityPolicy,
)

__all__ = [
    "OutputSecurityPolicy",
    "OutputPolicyError",
    "OutputEnvelope",
    "OutputDecision",
    "PipelineContext",
    "OutputGuardEngine",
    "OutputGuard",
]


def __getattr__(name: str) -> Any:
    if name in {"OutputGuardEngine", "OutputGuard"}:
        from harness.guardrails.output import engine

        return getattr(engine, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
