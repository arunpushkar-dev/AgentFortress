"""Component 6 (Observability) tests - Phase 8. Offline."""

from __future__ import annotations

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
from harness.observability.audit import AuditLedger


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
