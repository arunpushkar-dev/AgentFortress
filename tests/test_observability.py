"""Component 6 (Observability) tests - Phase 8. Offline."""

from __future__ import annotations

import json

import pytest

from harness.llm import Message, ScriptedLLMClient
from harness.llm.base import LLMResponse
from harness.observability import (
    Metrics,
    ObservedLLM,
    SessionObserver,
    Tracer,
    default_cases,
    run_evals,
)
from harness.observability.audit import GENESIS, AuditLedger, verify_records


def test_metrics_accumulate_and_cost():
    m = Metrics()
    m.record_model({"prompt_tokens": 1000, "completion_tokens": 500}, 0.5, "gpt-4o-mini")
    m.record_tool("read", allowed=True)
    m.record_tool("bash", allowed=False)
    d = m.as_dict()
    assert d["model_calls"] == 1 and d["tokens_in"] == 1000
    assert d["tool_calls"] == 2 and d["tools_denied"] == 1
    assert d["cost_usd"] > 0  # priced model


def test_tracer_saves_trace(tmp_path):
    tr = Tracer(trace_id="abc")
    tr.add_span("model_call", 0.1, model="x")
    tr.add_span("tool_call", 0.05, tool="read")
    path = tr.save(tmp_path)
    assert path.exists()
    assert len(tr.trace.spans) == 2


class _EchoLLM:
    def chat(self, messages, **kw):
        return LLMResponse(
            content="hi", model="m", usage={"prompt_tokens": 10, "completion_tokens": 2}
        )


def test_observed_llm_records_model_call(tmp_path):
    obs = SessionObserver(ledger=AuditLedger(tmp_path / "l.jsonl"), actor="Tester")
    wrapped = ObservedLLM(_EchoLLM(), obs)
    wrapped.chat([Message("user", "hi")])
    s = obs.summary()
    assert s["model_calls"] == 1 and s["tokens_in"] == 10
    # a structured model_call log line was written
    assert any(e["type"] == "model_call" for e in AuditLedger(tmp_path / "l.jsonl").read())


def test_default_evals_pass():
    results = run_evals(default_cases())
    assert results and all(r.passed for r in results), [r.detail for r in results if not r.passed]


def test_scripted_still_works_through_observer(tmp_path):
    obs = SessionObserver()
    wrapped = ObservedLLM(ScriptedLLMClient(replies=["ok"]), obs)
    assert wrapped.chat([Message("user", "x")]).content == "ok"
    assert obs.summary()["model_calls"] == 1


# --------------------------------------------------------------------------- #
# tamper-evidence: hash-chained audit ledger (IMP-006)
# --------------------------------------------------------------------------- #


def test_ledger_chain_links_each_record(tmp_path):
    led = AuditLedger(tmp_path / "l.jsonl")
    r0 = led.append({"type": "guardrail_decision", "n": 0})
    r1 = led.append({"type": "guardrail_decision", "n": 1})
    r2 = led.append({"type": "guardrail_decision", "n": 2})
    # first record anchors at genesis; each subsequent prev == predecessor hash
    assert r0["prev"] == GENESIS
    assert r1["prev"] == r0["hash"]
    assert r2["prev"] == r1["hash"]
    # every record carries a 64-hex-char sha256 digest
    assert all(len(r["hash"]) == 64 for r in (r0, r1, r2))


def test_verify_passes_on_intact_ledger(tmp_path):
    led = AuditLedger(tmp_path / "l.jsonl")
    for i in range(5):
        led.append({"type": "model_call", "i": i})
    result = led.verify()
    assert result.ok and bool(result) and result.count == 5
    assert result.broken_index is None


def test_verify_detects_empty_as_valid(tmp_path):
    assert AuditLedger(tmp_path / "missing.jsonl").verify().ok
    assert verify_records([]).ok


def test_verify_detects_content_tampering(tmp_path):
    path = tmp_path / "l.jsonl"
    led = AuditLedger(path)
    for i in range(4):
        led.append({"type": "guardrail_decision", "effect": "allow", "i": i})
    # Attacker flips a past decision allow -> deny, re-writing the line in place.
    records = led.read()
    records[1]["effect"] = "deny"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    result = AuditLedger(path).verify()
    assert not result.ok and result.broken_index == 1
    assert "hash mismatch" in result.reason


def test_verify_detects_deletion_and_reorder(tmp_path):
    path = tmp_path / "l.jsonl"
    led = AuditLedger(path)
    kept = [led.append({"type": "a2a_delegation", "i": i}) for i in range(4)]
    # Drop a middle record entirely (indices 0,2,3 remain) -> chain link breaks.
    survivors = [kept[0], kept[2], kept[3]]
    path.write_text("\n".join(json.dumps(r) for r in survivors) + "\n", encoding="utf-8")
    result = AuditLedger(path).verify()
    assert not result.ok and result.broken_index == 1
    assert "chain link" in result.reason


# --------------------------------------------------------------------------- #
# optional OpenTelemetry export (IMP-007) — off by default, graceful, offline
# --------------------------------------------------------------------------- #


def test_otel_off_by_default():
    from harness.config import OtelConfig
    from harness.observability import build_exporter

    cfg = OtelConfig()
    assert cfg.enabled is False
    assert build_exporter(cfg) is None  # disabled → nothing built, no OTel import


def test_otel_enabled_without_endpoint_is_noop():
    from harness.config import OtelConfig
    from harness.observability import build_exporter

    # Enabled but misconfigured (no endpoint) → degrade to no-op, never crash.
    assert build_exporter(OtelConfig(enabled=True, endpoint="")) is None


def test_otel_build_never_raises_when_enabled():
    """Enabled + endpoint returns either None (packages absent) or a real exporter —
    but NEVER raises. Robust whether or not opentelemetry is installed."""
    from harness.config import OtelConfig
    from harness.observability import OtelExporter, build_exporter

    exp = build_exporter(OtelConfig(enabled=True, endpoint="http://localhost:4318"))
    assert exp is None or isinstance(exp, OtelExporter)
    if exp is not None:
        exp.shutdown()


def test_observer_flush_without_exporter_is_noop():
    obs = SessionObserver()
    obs.tracer.add_span("model_call", 0.01, model="x")
    obs.flush()  # no exporter configured → silently does nothing


def test_otel_export_emits_session_span_tree():
    """With the OTel SDK present, a session exports as a `session` root span (whose
    attributes carry the metrics summary) plus one child span per recorded step.
    Uses an in-memory exporter — no collector/network, stays offline. Skipped when
    the optional OTel packages are not installed."""
    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from harness.observability import Metrics, OtelExporter, Tracer

    mem = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(mem))

    tracer = Tracer(trace_id="deadbeef")
    tracer.add_span("model_call", 0.02, model="gpt-4o-mini")
    tracer.add_span("tool_call", 0.01, tool="read")
    metrics = Metrics()
    metrics.record_model({"prompt_tokens": 10, "completion_tokens": 3}, 0.02, "gpt-4o-mini")

    OtelExporter(provider, "agentfortress").export_session(tracer.trace, metrics)

    spans = {s.name: s for s in mem.get_finished_spans()}
    assert set(spans) == {"session", "model_call", "tool_call"}
    assert spans["session"].attributes["agentfortress.trace_id"] == "deadbeef"
    assert spans["session"].attributes["metric.model_calls"] == 1
    assert spans["session"].attributes["metric.tokens_in"] == 10
    assert spans["model_call"].attributes["model"] == "gpt-4o-mini"
