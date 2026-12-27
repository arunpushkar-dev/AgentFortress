"""SessionObserver + ObservedLLM - the glue that records model/tool activity.

``ObservedLLM`` wraps any LLM client and times every call, feeding the observer.
``SessionObserver`` accumulates metrics, records spans on a tracer, and (when
given a ledger) writes structured model/tool log lines. It is entirely optional -
the loop runs identically without it.
"""

from __future__ import annotations

import time
from typing import Any

from harness.llm.base import LLMClient, LLMResponse, Message
from harness.observability.audit import AuditLedger
from harness.observability.metrics import Metrics
from harness.observability.tracing import Tracer


class SessionObserver:
    def __init__(
        self,
        *,
        tracer: Tracer | None = None,
        metrics: Metrics | None = None,
        ledger: AuditLedger | None = None,
        actor: str = "",
        exporter: Any | None = None,
    ) -> None:
        self.tracer = tracer or Tracer()
        self.metrics = metrics or Metrics()
        self.ledger = ledger
        self.actor = actor
        # Optional OpenTelemetry exporter (off by default). See observability/otel.py.
        self.exporter = exporter

    def record_model_call(self, latency_s: float, usage: dict, model: str) -> None:
        self.metrics.record_model(usage, latency_s, model)
        self.tracer.add_span("model_call", latency_s, model=model, usage=usage)
        self._log(
            {"type": "model_call", "model": model, "latency_s": round(latency_s, 4), "usage": usage}
        )

    def record_tool_call(self, name: str, allowed: bool, duration_s: float, ok: bool) -> None:
        self.metrics.record_tool(name, allowed)
        self.tracer.add_span("tool_call", duration_s, tool=name, allowed=allowed, ok=ok)
        self._log(
            {
                "type": "tool_call",
                "tool": name,
                "allowed": allowed,
                "ok": ok,
                "duration_s": round(duration_s, 4),
            }
        )

    def summary(self) -> dict:
        return {"trace_id": self.tracer.trace.trace_id, **self.metrics.as_dict()}

    def flush(self) -> None:
        """Export this session's trace + metrics via OTel if an exporter is set.

        A no-op (and never raises) when export is disabled — the common case.
        """
        if self.exporter is None:
            return
        try:
            self.exporter.export_session(self.tracer.trace, self.metrics)
        except Exception:  # noqa: BLE001 — telemetry export must never break a session
            pass

    def _log(self, event: dict) -> None:
        if self.ledger is not None:
            self.ledger.append(
                {"actor": self.actor, "trace_id": self.tracer.trace.trace_id, **event}
            )


class ObservedLLM:
    """Wraps an LLM client, timing each call and reporting to a SessionObserver."""

    def __init__(self, base: LLMClient, observer: SessionObserver) -> None:
        self.base = base
        self.observer = observer

    def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        start = time.perf_counter()
        response = self.base.chat(messages, **kwargs)
        latency = time.perf_counter() - start
        self.observer.record_model_call(latency, response.usage or {}, response.model)
        return response
