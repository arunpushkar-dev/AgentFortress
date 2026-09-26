"""The immutable audit ledger (append-only JSONL).

Every guardrail decision - and later every model call, tool call and inter-agent
message - is appended here as one JSON line. Append-only is the point: the ledger
is the tamper-evident record that makes the fortress accountable (ASI10). Phase 8
adds richer tracing/metrics on top; the ledger contract is fixed here.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Compute the repo root locally (not via harness.config) to keep this module a
# dependency leaf - the guardrail engine imports it, and importing config here
# would create a cycle (config -> guardrails.profiles -> ... -> audit -> config).
REPO_ROOT = Path(__file__).resolve().parents[2]

_DEFAULT_LEDGER = REPO_ROOT / ".harness" / "audit" / "ledger.jsonl"
_LOCK = threading.Lock()


def ledger_path(explicit: str | Path | None = None) -> Path:
    """Resolve the ledger path (explicit arg > env override > default)."""
    if explicit is not None:
        return Path(explicit)
    override = os.environ.get("AGENTFORTRESS_AUDIT_LEDGER")
    return Path(override) if override else _DEFAULT_LEDGER


class AuditLedger:
    """A thread-safe, append-only writer/reader for the decision ledger."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = ledger_path(path)

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append one event, stamping it with a UTC timestamp. Returns the record."""
        record = {"ts": datetime.now(UTC).isoformat(), **event}
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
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

    def clear(self) -> None:
        """Remove the ledger file (test/dev convenience; never called in prod flows)."""
        if self.path.exists():
            self.path.unlink()
