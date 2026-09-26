"""Final end-to-end demo test - Phase 11 (the global Definition of Done).

Runs the full authorized pentest engagement offline and asserts the whole chain:
human scope authorization, Lead orchestration across the matrix, findings from
each stage, a written report, and a complete audit trail.
"""

from __future__ import annotations

import demo
from harness.environment.scope import ScopeStore
from harness.observability.audit import AuditLedger


def test_full_authorized_engagement(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_SCOPES", str(tmp_path / "scopes.json"))
    # Redirect the engagement workspace into tmp so the test is hermetic.
    monkeypatch.setattr(demo, "ENGAGEMENTS", tmp_path / "engagements")

    summary = demo.run_pentest_demo("scoped.example.com")

    # 1. The Lead orchestrated the full methodology across the matrix.
    assert summary["delegations"] == [
        "Pentest Lead->Recon",
        "Pentest Lead->Scanner",
        "Pentest Lead->Enumerator",
        "Pentest Lead->Vuln Analyst",
        "Pentest Lead->Reporter",
    ]

    # 2. Each stage produced findings (recon/scan/enum/analysis).
    severities = {f["severity"] for f in summary["findings"]}
    assert len(summary["findings"]) >= 4
    assert "medium" in severities  # the vuln analyst's assessed issue

    # 3. A report was written to the engagement workspace.
    assert summary["report_exists"] is True

    # 4. The scope was authorized (the human-approval gate).
    assert ScopeStore().is_authorized("scoped.example.com", "scan:active")

    # 5. Everything is on the audit ledger (guardrail decisions + delegations).
    events = AuditLedger(summary["ledger_path"]).read()
    assert any(e["type"] == "a2a_delegation" for e in events)
    assert any(e["type"] == "guardrail_decision" for e in events)
