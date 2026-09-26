"""Tool primitives: the structured result, the execution context, and errors.

Tools are the *execution* layer - deterministic Python that does real work while
the model does the reasoning. Every tool returns a structured :class:`ToolResult`
(including on failure) so the loop can always observe a well-formed outcome.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class ToolError(Exception):
    """Raise inside a tool to signal a clean, expected failure (becomes ToolResult.error)."""


@dataclass
class ToolContext:
    """Ambient state the harness injects into tools (never shown to the model).

    Phase 2 needs only a scoped workspace. Later phases attach the sandbox
    (Phase 5), the memory stores (Phase 6), and the A2A broker (Phase 7).
    """

    workspace: Path
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """The uniform outcome of any tool call."""

    ok: bool
    content: str = ""
    error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def success(cls, content: str, **meta: Any) -> ToolResult:
        return cls(ok=True, content=content, meta=meta)

    @classmethod
    def failure(cls, error: str, **meta: Any) -> ToolResult:
        return cls(ok=False, error=error, meta=meta)

    def observation(self) -> str:
        """Render this result as the text observation the loop feeds back to the model."""
        if self.ok:
            return self.content
        return f"ERROR: {self.error}"
