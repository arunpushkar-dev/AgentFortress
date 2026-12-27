"""Shared types for the guardrail engine: Actions, Decisions, and eval context.

Kept in their own module so the engine and every check can import them without
cycles. An *action* is any thing an agent tries to do; the engine returns a
*decision* (allow / deny / needs_approval) for it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Effect = Literal["allow", "deny", "needs_approval"]

# Action kinds the engine understands (filled in across phases).
TOOL_CALL = "tool_call"
MODEL_CALL = "model_call"
SANDBOX_COMMAND = "sandbox_command"
MEMORY_WRITE = "memory_write"
DELEGATION = "delegation"
OUTPUT = "output"
INPUT = "input"


@dataclass
class Action:
    """Something an agent is attempting. Only the fields relevant to ``kind`` are set."""

    kind: str
    tool: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    command: str | None = None  # sandbox_command
    text: str | None = None  # input / output
    peer: str | None = None  # delegation callee role
    label: str | None = None  # named high-impact action (autonomy approvals)
    meta: dict[str, Any] = field(default_factory=dict)

    # Convenience constructors -------------------------------------------------
    @classmethod
    def tool_call(cls, tool: str, args: dict[str, Any] | None = None) -> Action:
        return cls(kind=TOOL_CALL, tool=tool, args=args or {})

    @classmethod
    def sandbox_command(cls, command: str) -> Action:
        return cls(kind=SANDBOX_COMMAND, command=command)

    @classmethod
    def delegation(cls, caller_role: str, peer: str) -> Action:
        return cls(kind=DELEGATION, peer=peer, meta={"caller_role": caller_role})

    @classmethod
    def approval(cls, label: str) -> Action:
        return cls(kind="autonomy", label=label)


@dataclass
class EvalContext:
    """Live counters/authorizations the engine needs beyond the profile itself."""

    tool_calls_this_turn: int = 0
    delegation_depth: int = 0
    fte_tool_grants: list[str] | None = None  # least-agency allow-list from the manifest
    authorized_scopes: list[str] = field(default_factory=list)
    approvals: list[str] = field(default_factory=list)  # human approvals already granted
    # Live session-cumulative resource usage (LLM10 budget enforcement).
    session_cost_usd: float = 0.0
    session_tokens: int = 0
    session_elapsed_s: float = 0.0


@dataclass
class Decision:
    """The engine's verdict for one action."""

    effect: Effect
    reason: str = ""
    control: str = ""  # e.g. "ASI02" - which control family fired

    @property
    def allowed(self) -> bool:
        return self.effect == "allow"

    @property
    def needs_approval(self) -> bool:
        return self.effect == "needs_approval"

    def as_dict(self) -> dict[str, Any]:
        return {"effect": self.effect, "reason": self.reason, "control": self.control}

    @classmethod
    def allow(cls, control: str = "", reason: str = "") -> Decision:
        return cls("allow", reason, control)

    @classmethod
    def deny(cls, control: str, reason: str) -> Decision:
        return cls("deny", reason, control)

    @classmethod
    def approval(cls, control: str, reason: str) -> Decision:
        return cls("needs_approval", reason, control)
