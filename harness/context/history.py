"""History strategies - how much of the conversation to send each model call.

The loop keeps full-fidelity history in memory (short-term memory). A *history
strategy* decides what subset/summary to actually send to the model, which is
where token budgets get managed. Strategies are pluggable so an FTE can start on
``FullHistory`` and graduate to compaction without touching the loop.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from harness.llm.base import Message


class HistoryStrategy(Protocol):
    def select(self, messages: list[Message]) -> list[Message]:
        """Return the messages to send this call (the system message is index 0)."""
        ...


class FullHistory:
    """Send everything. Simplest, most faithful; unbounded token growth."""

    def select(self, messages: list[Message]) -> list[Message]:
        return list(messages)


class WindowedHistory:
    """Always keep the system message + the most recent ``max_turns`` messages."""

    def __init__(self, max_turns: int = 20) -> None:
        self.max_turns = max_turns

    def select(self, messages: list[Message]) -> list[Message]:
        if not messages:
            return []
        system, rest = messages[:1], messages[1:]
        if len(rest) <= self.max_turns:
            return list(messages)
        return system + rest[-self.max_turns :]


def _naive_summary(dropped: list[Message]) -> str:
    return f"[{len(dropped)} earlier message(s) elided to stay within the context budget]"


class CompactingHistory:
    """Keep system + recent tail; collapse the middle into a summary message.

    ``summarizer`` defaults to a deterministic, offline placeholder. A real
    summarizer (an LLM call) can be injected without changing the loop.
    """

    def __init__(
        self,
        keep_recent: int = 10,
        summarizer: Callable[[list[Message]], str] = _naive_summary,
    ) -> None:
        self.keep_recent = keep_recent
        self.summarizer = summarizer

    def select(self, messages: list[Message]) -> list[Message]:
        if len(messages) <= self.keep_recent + 1:
            return list(messages)
        system, rest = messages[:1], messages[1:]
        recent = rest[-self.keep_recent :]
        dropped = rest[: -self.keep_recent]
        summary = Message("system", self.summarizer(dropped))
        return system + [summary] + recent
