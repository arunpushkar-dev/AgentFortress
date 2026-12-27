"""Optional OpenTelemetry export (OFF by default).

The fortress always records traces/metrics internally (`tracing.py`, `metrics.py`);
this module is the *bridge* that, when an operator turns it on
(`settings/harness.yaml` → `observability.otel.enabled: true`), ships them to an
OTLP collector so they land in an enterprise monitoring stack.

Design guarantees:
- **Off by default, zero cost when off.** `build_exporter` returns ``None`` unless
  explicitly enabled, so nothing here is constructed or imported on the hot path.
- **No core dependency.** The OpenTelemetry packages are an opt-in extra
  (``pip install agentfortress[otel]``), lazily imported inside `build_exporter`.
  If they are missing it logs once and degrades to a no-op — never a hard failure.
- **Trace carries metrics.** Each session exports as one root ``session`` span (its
  attributes are the metrics summary) with a child span per recorded step, so both
  traces and metrics reach the collector over a single, simple code path.
"""

from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING, Any

logger = logging.getLogger(__name__)

if TYPE_CHECKING:  # import only for type-checkers; never at runtime
    from harness.config import OtelConfig
    from harness.observability.metrics import Metrics
    from harness.observability.tracing import Trace


def _attr_value(v: Any) -> Any:
    """Coerce an attribute to an OTel-legal value (primitive / list of primitives)."""
    if isinstance(v, (str, bool, int, float)):
        return v
    if isinstance(v, (list, tuple)) and all(isinstance(x, (str, bool, int, float)) for x in v):
        return list(v)
    return json.dumps(v, default=str)  # dicts / nested → compact JSON string


def _flatten(attrs: dict | None, prefix: str = "") -> dict:
    return {f"{prefix}{k}": _attr_value(v) for k, v in (attrs or {}).items()}


def _metric_attrs(metrics: Metrics | None) -> dict:
    if metrics is None:
        return {}
    return _flatten(metrics.as_dict(), prefix="metric.")


class OtelExporter:
    """Wraps an OTel ``TracerProvider`` and emits one span tree per session.

    Constructed by :func:`build_exporter` (with an OTLP provider) in production; a
    test can construct it directly with an in-memory provider to verify emission
    offline — no collector or network required.
    """

    def __init__(self, tracer_provider: Any, service_name: str = "agentfortress") -> None:
        self._provider = tracer_provider
        self._tracer = tracer_provider.get_tracer("agentfortress")
        self.service_name = service_name

    def export_session(self, trace: Trace, metrics: Metrics | None = None) -> None:
        """Emit the session's trace (+ metrics as root-span attributes).

        We only have per-span durations, so the timeline is reconstructed by laying
        spans end-to-end backwards from "now"; absolute offsets are approximate but
        durations and ordering are exact.
        """
        from opentelemetry import trace as otel_trace

        total = sum(s.duration_s for s in trace.spans)
        now_ns = time.time_ns()
        start_ns = now_ns - int(total * 1e9)
        root = self._tracer.start_span(
            "session",
            start_time=start_ns,
            attributes={"agentfortress.trace_id": trace.trace_id, **_metric_attrs(metrics)},
        )
        try:
            ctx = otel_trace.set_span_in_context(root)
            cursor = start_ns
            for s in trace.spans:
                dur_ns = int(s.duration_s * 1e9)
                child = self._tracer.start_span(
                    s.name, context=ctx, start_time=cursor, attributes=_flatten(s.attrs)
                )
                child.end(end_time=cursor + dur_ns)
                cursor += dur_ns
        finally:
            root.end(end_time=now_ns)

    def shutdown(self) -> None:
        """Force-flush and release the provider (safe to call more than once)."""
        try:
            self._provider.shutdown()
        except Exception:  # noqa: BLE001 — shutdown must never raise into the caller
            pass


def build_exporter(config: OtelConfig | None) -> OtelExporter | None:
    """Build an exporter from config, or ``None`` when disabled/unavailable.

    Never raises: a missing endpoint or missing OTel packages log a warning and
    return ``None`` so a misconfiguration degrades to "no export", not a crash.
    """
    if config is None or not getattr(config, "enabled", False):
        return None
    endpoint = (getattr(config, "endpoint", "") or "").rstrip("/")
    if not endpoint:
        logger.warning("OTel export enabled but no endpoint configured; skipping export.")
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning(
            "OTel export enabled but packages are not installed; "
            "run `pip install agentfortress[otel]`. Skipping export."
        )
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": config.service_name}))
    span_exporter = OTLPSpanExporter(
        endpoint=f"{endpoint}/v1/traces", headers=dict(config.headers) or None
    )
    provider.add_span_processor(BatchSpanProcessor(span_exporter))
    return OtelExporter(provider, config.service_name)
