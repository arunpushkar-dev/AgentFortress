"""Component 3: the Context builder.

Assembles the layered context for a model call:
  1. identity + intent (who the agent is, the outcome it owns)
  2. its system prompt (the four jobs)
  3. static always-on context (policies, rules of engagement)
  4. retrieved knowledge (RAG - populated in Phase 6)
  5. tool docs + protocol (appended by the loop)

and applies the FTE's :class:`HistoryStrategy` when turning the running message
list into the actual call payload.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from harness.context.history import FullHistory, HistoryStrategy
from harness.fte.registry import FTE
from harness.llm.base import Message


def build_system_content(
    fte: FTE,
    *,
    knowledge: list[str] | None = None,
) -> str:
    """Layer an FTE's base system content (everything except tool docs)."""
    parts: list[str] = [f"# Intent\n{fte.intent}", fte.system_prompt_text().strip()]
    parts.extend(fte.static_context())
    if knowledge:
        parts.append("# Retrieved knowledge\n" + "\n\n".join(knowledge))
    return "\n\n".join(p for p in parts if p)


@dataclass
class ContextBuilder:
    """Turns the running message list into the payload sent to the model."""

    history: HistoryStrategy = field(default_factory=FullHistory)

    def assemble(self, messages: list[Message]) -> list[Message]:
        return self.history.select(messages)
