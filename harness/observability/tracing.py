"""Traces: a span per unit of work, grouped by a session trace-id.

A trace tells the story of one session - each model call and tool call is a span
with a duration and attributes. Traces persist to the trace dir so the UI (and
humans) can replay exactly what an agent did and how long each step took.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Span:
    name: str
    duration_s: float
    attrs: dict = field(default_factory=dict)


@dataclass
class Trace:
    trace_id: str
    spans: list[Span] = field(default_factory=list)

    def add(self, name: str, duration_s: float, **attrs) -> Span:
        span = Span(name=name, duration_s=round(duration_s, 6), attrs=attrs)
        self.spans.append(span)
        return span

    def as_dict(self) -> dict:
        return {"trace_id": self.trace_id, "spans": [asdict(s) for s in self.spans]}


class Tracer:
    def __init__(self, trace_id: str | None = None) -> None:
        self.trace = Trace(trace_id or uuid.uuid4().hex)

    def add_span(self, name: str, duration_s: float, **attrs) -> Span:
        return self.trace.add(name, duration_s, **attrs)

    def timer(self) -> float:
        return time.perf_counter()

    def save(self, trace_dir: str | Path) -> Path:
        d = Path(trace_dir)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{self.trace.trace_id}.json"
        path.write_text(json.dumps(self.trace.as_dict(), indent=2), encoding="utf-8")
        return path
