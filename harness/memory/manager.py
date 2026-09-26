"""The MemoryManager - harness-owned long-term memory with write policy (ASI06).

Writes to long-term memory go through here, never directly from the model, so
the fortress controls *what* gets persisted and whether it is trusted:

  * ``remember`` - the agent's own synthesis (trusted); sanitised for injection,
    stored as a Finding + indexed for retrieval.
  * ``ingest`` - external content (web pages, docs). Governed by the profile's
    memory rules: untrusted content is quarantined (indexed but excluded from
    retrieval) or refused, per ``validate_sources`` / ``quarantine_untrusted``.
  * ``recall`` - retrieval; returns trusted knowledge only by default.
"""

from __future__ import annotations

from harness.context.sanitize import strip_untrusted
from harness.guardrails.profiles import MemoryRules
from harness.memory.findings import Finding, FindingsStore
from harness.memory.vector import VectorStore


class MemoryPolicyError(RuntimeError):
    """Raised when a memory write violates the profile's memory rules."""


class MemoryManager:
    def __init__(self, findings: FindingsStore, vectors: VectorStore, rules: MemoryRules) -> None:
        self.findings = findings
        self.vectors = vectors
        self.rules = rules

    def remember(
        self,
        note: str,
        *,
        author: str = "",
        title: str = "",
        severity: str = "info",
        tags: list[str] | None = None,
    ) -> Finding:
        """Persist the agent's own synthesis as a trusted finding + index it."""
        clean = strip_untrusted(note).text  # defence-in-depth even for agent text
        finding = self.findings.add(
            Finding(
                title=title or clean[:60],
                detail=clean,
                severity=severity,
                author=author,
                source="agent",
                tags=tags or [],
            )
        )
        self.vectors.add(clean, source=f"finding:{author}", trusted=True)
        return finding

    def ingest(self, text: str, *, source: str, trusted: bool = False) -> bool:
        """Index external content under the memory policy. Returns True if retrievable.

        Untrusted content is quarantined (indexed, not retrievable) when the
        profile allows quarantine; refused when it requires validated sources and
        does not allow quarantine.
        """
        if not trusted:
            if self.rules.quarantine_untrusted:
                self.vectors.add(text, source=source, trusted=False)  # quarantined
                return False
            if self.rules.validate_sources:
                raise MemoryPolicyError(f"untrusted source '{source}' refused (validate_sources)")
        self.vectors.add(text, source=source, trusted=trusted)
        return trusted

    def recall(self, query: str, k: int = 3) -> str:
        """Retrieve trusted knowledge relevant to the query, formatted for context."""
        hits = self.vectors.search(query, k=k)
        if not hits:
            return "(no relevant memory)"
        return "\n".join(f"[{e.source}] {e.text}" for e, _score in hits)

    def consolidate(self) -> int:
        """Consolidation hook (harness-owned write trigger). Returns findings count.

        A richer implementation would summarise the session into durable notes;
        for now it reports how many findings the engagement holds.
        """
        return len(self.findings.all())
