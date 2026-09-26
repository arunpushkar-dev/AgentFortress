"""An in-process vector store with source validation (ASI06).

Every entry carries its ``source`` and a ``trusted`` flag. Untrusted content
(e.g. scraped web pages, inbound A2A payloads) can be *quarantined*: stored for
provenance but excluded from retrieval so it cannot poison an agent's context.
This is the memory-poisoning defence: retrieval only surfaces trusted knowledge
unless a caller explicitly opts in.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from harness.memory.embeddings import cosine, embed


@dataclass
class Entry:
    text: str
    source: str
    trusted: bool = True
    meta: dict = field(default_factory=dict)
    vector: list[float] = field(default_factory=list)


class VectorStore:
    def __init__(self, embed_fn: Callable[[str], list[float]] = embed) -> None:
        self._embed = embed_fn
        self._entries: list[Entry] = []

    def add(
        self, text: str, source: str, *, trusted: bool = True, meta: dict | None = None
    ) -> Entry:
        entry = Entry(
            text=text, source=source, trusted=trusted, meta=meta or {}, vector=self._embed(text)
        )
        self._entries.append(entry)
        return entry

    def search(
        self, query: str, k: int = 3, *, include_untrusted: bool = False
    ) -> list[tuple[Entry, float]]:
        """Return the top-k most similar entries. Untrusted entries are excluded by default."""
        qv = self._embed(query)
        scored = [
            (e, cosine(qv, e.vector)) for e in self._entries if (e.trusted or include_untrusted)
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return [(e, s) for e, s in scored[:k] if s > 0.0]

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def quarantined(self) -> list[Entry]:
        return [e for e in self._entries if not e.trusted]
