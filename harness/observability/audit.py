"""The immutable audit ledger (append-only, hash-chained JSONL).

Every guardrail decision - and later every model call, tool call and inter-agent
message - is appended here as one JSON line. Append-only is the point: the ledger
is the tamper-evident record that makes the fortress accountable (ASI10).

**Tamper-evidence (IMP-006).** Append-only on its own is a convention, not a
guarantee - a process with write access could still rewrite history. So every
record carries a SHA-256 ``hash`` over its own canonical content *and* a ``prev``
link to the preceding record's hash, forming a chain anchored at a fixed genesis
value. Any edit, reorder, insertion, or mid-stream deletion breaks a link and is
detected by :func:`verify_records` (CLI: ``agentfortress audit --verify``).

Honest limitation: a bare hash chain cannot by itself detect *tail truncation*
(dropping the newest records leaves a shorter but internally consistent chain).
Detecting that needs an external anchor - persisting/signing the head hash
elsewhere - which is a future item; mid-history tampering, the common case, is
caught here.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Compute the repo root locally (not via harness.config) to keep this module a
# dependency leaf - the guardrail engine imports it, and importing config here
# would create a cycle (config -> guardrails.profiles -> ... -> audit -> config).
REPO_ROOT = Path(__file__).resolve().parents[2]

_DEFAULT_LEDGER = REPO_ROOT / ".harness" / "audit" / "ledger.jsonl"
_LOCK = threading.Lock()

# The chain's anchor: the `prev` of the very first record. A fixed, well-known
# value so an intact chain always starts the same way.
GENESIS = "0" * 64


def ledger_path(explicit: str | Path | None = None) -> Path:
    """Resolve the ledger path (explicit arg > env override > default)."""
    if explicit is not None:
        return Path(explicit)
    override = os.environ.get("AGENTFORTRESS_AUDIT_LEDGER")
    return Path(override) if override else _DEFAULT_LEDGER


def _canonical(record: dict[str, Any]) -> str:
    """Deterministic serialization of a record for hashing.

    Excludes the ``hash`` field (which commits to everything else) and sorts keys
    so the digest is independent of insertion order.
    """
    body = {k: v for k, v in record.items() if k != "hash"}
    return json.dumps(body, sort_keys=True, ensure_ascii=False, default=str)


def _hash_record(record: dict[str, Any]) -> str:
    """SHA-256 over a record's canonical content (``ts``, ``prev`` and payload)."""
    return hashlib.sha256(_canonical(record).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of verifying a ledger's hash chain."""

    ok: bool
    count: int
    broken_index: int | None = None
    reason: str | None = None

    def __bool__(self) -> bool:  # truthy iff intact
        return self.ok


def verify_records(records: list[dict[str, Any]]) -> VerificationResult:
    """Verify an in-order list of records forms an intact hash chain.

    Detects content edits (recomputed hash mismatch) and reorder / insertion /
    mid-stream deletion (``prev`` does not match the preceding record's hash).
    An empty ledger is trivially valid.
    """
    prev = GENESIS
    for i, rec in enumerate(records):
        if "hash" not in rec or "prev" not in rec:
            return VerificationResult(False, len(records), i, "record is not hash-chained")
        if rec["hash"] != _hash_record(rec):
            return VerificationResult(
                False, len(records), i, "content hash mismatch (record was altered)"
            )
        if rec.get("prev") != prev:
            return VerificationResult(
                False,
                len(records),
                i,
                "broken chain link (record reordered, inserted, or a predecessor deleted)",
            )
        prev = rec["hash"]
    return VerificationResult(True, len(records))


class AuditLedger:
    """A thread-safe, append-only, hash-chained writer/reader for the ledger.

    Chain continuity assumes a single writer per ledger path - the fortress
    convention (one ``AuditLedger`` per path, writes serialized by ``_LOCK``).
    The in-memory ``_last_hash`` is initialized lazily from the file tail.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = ledger_path(path)
        self._last_hash: str | None = None

    def _read_last_hash(self) -> str:
        """Return the hash of the last chained record, or GENESIS if none."""
        if not self.path.exists():
            return GENESIS
        last = GENESIS
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                last = json.loads(line).get("hash", GENESIS)
        return last

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append one event: stamp a UTC timestamp, link + hash it. Returns the record."""
        with _LOCK:
            if self._last_hash is None:
                self._last_hash = self._read_last_hash()
            record: dict[str, Any] = {"ts": datetime.now(UTC).isoformat(), **event}
            record["prev"] = self._last_hash
            record["hash"] = _hash_record(record)
            line = json.dumps(record, ensure_ascii=False, default=str)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            self._last_hash = record["hash"]
        return record

    def read(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Read events (oldest first). ``limit`` returns the most recent N."""
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if limit is not None:
            lines = lines[-limit:]
        out: list[dict[str, Any]] = []
        for line in lines:
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def verify(self) -> VerificationResult:
        """Verify the full on-disk chain is intact (reads every record)."""
        return verify_records(self.read())

    def clear(self) -> None:
        """Remove the ledger file (test/dev convenience; never called in prod flows)."""
        if self.path.exists():
            self.path.unlink()
        self._last_hash = None
