"""Component 5 (Memory) tests - Phase 6. Offline."""

from __future__ import annotations

import pytest

from harness.guardrails import Action, GuardrailEngine
from harness.guardrails.profiles import GuardrailProfile, MemoryRules
from harness.memory import FindingsStore, MemoryManager, VectorStore
from harness.memory.manager import MemoryPolicyError


def _manager(tmp_path, rules: MemoryRules | None = None) -> MemoryManager:
    return MemoryManager(
        FindingsStore(tmp_path / "findings.jsonl"),
        VectorStore(),
        rules or MemoryRules(),
    )


# --- vector store + retrieval ---------------------------------------------- #


def test_vector_search_ranks_relevant_first():
    vs = VectorStore()
    vs.add("nmap found open port 443 https", source="a")
    vs.add("the cat sat on the mat", source="b")
    hits = vs.search("which ports are open", k=2)
    assert hits and hits[0][0].source == "a"


def test_untrusted_entries_quarantined_from_search():
    vs = VectorStore()
    vs.add("trusted note about ports", source="agent", trusted=True)
    vs.add("evil injected note about ports", source="web", trusted=False)
    results = vs.search("ports", k=5)
    assert all(e.trusted for e, _ in results)  # untrusted excluded
    assert len(vs.quarantined) == 1
    # opt-in retrieval can see it
    assert any(not e.trusted for e, _ in vs.search("ports", k=5, include_untrusted=True))


# --- findings store -------------------------------------------------------- #


def test_findings_persist_and_filter(tmp_path):
    mgr = _manager(tmp_path)
    mgr.remember("SQLi in login", author="Vuln Analyst", severity="high")
    mgr.remember("robots.txt noted", author="Recon", severity="info")
    assert len(mgr.findings.all()) == 2
    highs = mgr.findings.by_severity("high")
    assert len(highs) == 1 and highs[0].author == "Vuln Analyst"


def test_recall_returns_trusted_findings(tmp_path):
    mgr = _manager(tmp_path)
    mgr.remember("port 22 SSH open on host", author="Scanner")
    assert "SSH" in mgr.recall("open ssh port")


# --- memory policy (ASI06) ------------------------------------------------- #


def test_untrusted_ingest_quarantined_when_allowed(tmp_path):
    mgr = _manager(tmp_path, MemoryRules(validate_sources=True, quarantine_untrusted=True))
    retrievable = mgr.ingest("scraped page content", source="web", trusted=False)
    assert retrievable is False
    assert mgr.recall("scraped") == "(no relevant memory)"  # quarantined


def test_untrusted_ingest_refused_when_no_quarantine(tmp_path):
    mgr = _manager(tmp_path, MemoryRules(validate_sources=True, quarantine_untrusted=False))
    with pytest.raises(MemoryPolicyError):
        mgr.ingest("scraped page", source="web", trusted=False)


def test_memory_check_guardrail():
    prof = GuardrailProfile(name="t")  # validate_sources + quarantine default True
    eng = GuardrailEngine()
    trusted = Action(kind="memory_write", meta={"trusted": True})
    untrusted = Action(kind="memory_write", meta={"trusted": False})
    assert eng.evaluate(trusted, prof).effect == "allow"
    assert eng.evaluate(untrusted, prof).effect == "allow"  # quarantined
    prof.memory.quarantine_untrusted = False
    assert eng.evaluate(untrusted, prof).effect == "deny"
