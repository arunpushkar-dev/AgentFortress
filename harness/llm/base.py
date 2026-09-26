"""Provider-agnostic LLM interface.

The whole harness talks to models through this tiny surface so that OpenAI,
Kimi/Moonshot, and self-hosted Ollama are all interchangeable (they are all
OpenAI-SDK-compatible). Tests swap in :class:`ScriptedLLMClient` to run the loop
fully offline with no network and no keys.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

# Roles we use. "tool" arrives in Phase 2 (ReAct tool results).
Role = str  # "system" | "user" | "assistant" | "tool"


@dataclass
class Message:
    """One chat message. Kept deliberately small and JSON-serialisable."""

    role: Role
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass
class LLMResponse:
    """A model completion plus optional bookkeeping (usage feeds Phase 8 metrics)."""

    content: str
    model: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    raw: Any = None


@runtime_checkable
class LLMClient(Protocol):
    """The one method the harness depends on. Anything with this shape works."""

    def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        """Return the assistant's next message given the full conversation so far."""
        ...
