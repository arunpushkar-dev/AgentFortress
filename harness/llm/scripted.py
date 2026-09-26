"""A deterministic, offline LLM client for tests and dry runs.

This is a first-class harness citizen (not test-only) because the entire system
is designed to be provable without network or API keys. It records every batch
of messages it is handed, which is exactly how we assert "full history is
replayed across turns" (the Phase 1 Definition of Done).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from harness.llm.base import LLMResponse, Message


class ScriptedLLMClient:
    """Returns canned replies in order; captures the messages sent each call.

    Two modes:
      * ``replies=[...]``  - pop the next canned string per ``chat`` call.
      * ``responder=fn``   - call ``fn(messages)`` to compute the reply string.
    """

    def __init__(
        self,
        replies: list[str] | None = None,
        *,
        responder: Callable[[list[Message]], str] | None = None,
        model: str = "scripted",
    ) -> None:
        self._replies = list(replies or [])
        self._responder = responder
        self._model = model
        # Full audit trail of what the loop actually sent to the "model".
        self.calls: list[list[Message]] = []

    def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        # Snapshot the exact history handed to us this turn (copy, not alias).
        self.calls.append([Message(m.role, m.content) for m in messages])
        if self._responder is not None:
            content = self._responder(messages)
        elif self._replies:
            content = self._replies.pop(0)
        else:
            content = ""
        return LLMResponse(content=content, model=self._model, usage={}, raw=None)

    @property
    def last_sent(self) -> list[Message]:
        """The messages handed to the most recent ``chat`` call."""
        return self.calls[-1] if self.calls else []
