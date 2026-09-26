"""The long-term findings/notes store (append-only JSONL per engagement).

Findings are the durable, structured output an FTE crew produces (e.g. a Recon
observation, a discovered service, a suspected vulnerability). They persist
across sessions so a later stage (or a later run) can build on earlier work.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path


@dataclass
class Finding:
    title: str
    detail: str = ""
    severity: str = "info"  # info | low | medium | high | critical
    author: str = ""  # the FTE role that recorded it
    source: str = "agent"
    tags: list[str] = field(default_factory=list)
    ts: str = ""


class FindingsStore:
    """Append-only JSONL of :class:`Finding` for one engagement."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def add(self, finding: Finding) -> Finding:
        if not finding.ts:
            finding.ts = datetime.now(UTC).isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(finding), ensure_ascii=False) + "\n")
        return finding

    def all(self) -> list[Finding]:
        if not self.path.exists():
            return []
        out: list[Finding] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(Finding(**json.loads(line)))
        return out

    def by_severity(self, severity: str) -> list[Finding]:
        return [f for f in self.all() if f.severity == severity]
