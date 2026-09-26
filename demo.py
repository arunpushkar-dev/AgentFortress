"""Final end-to-end demo: an authorized, scoped pentest engagement (offline).

Drives the real pentest crew through the full methodology - recon -> scan ->
enumerate -> analyze -> report - entirely inside the fortress, with a human
scope authorization up front and every action audited. It uses scripted models
so the whole thing runs deterministically with no network and no API keys; a
live run swaps in a real backend and the Docker sandbox.

This lives at the repo root (NOT under harness/) because it is tenant/demo
logic - the generic harness must never contain pentest specifics.
"""

from __future__ import annotations

from harness.config import REPO_ROOT, load_settings
from harness.environment.scope import ScopeStore
from harness.fte import FTERegistry
from harness.llm import ScriptedLLMClient
from harness.observability.audit import AuditLedger
from harness.runtime import build_agent, build_broker

ENGAGEMENTS = REPO_ROOT / ".harness" / "engagements"


def _scripts(domain: str) -> dict[str, list[str]]:
    """Deterministic per-role scripts that exercise each stage's real tools."""
    return {
        "Pentest Lead": [
            'ACTION: {"tool": "delegate", "args": {"role": "Recon", "task": "passive recon of '
            + domain
            + '"}}',
            'ACTION: {"tool": "delegate", "args": {"role": "Scanner", "task": "scan in-scope hosts"}}',
            'ACTION: {"tool": "delegate", "args": {"role": "Enumerator", "task": "fingerprint services"}}',
            'ACTION: {"tool": "delegate", "args": {"role": "Vuln Analyst", "task": "assess risk"}}',
            'ACTION: {"tool": "delegate", "args": {"role": "Reporter", "task": "write the report"}}',
            "FINAL: engagement complete; report delivered",
        ],
        "Recon": [
            'ACTION: {"tool": "remember", "args": {"note": "Subdomains: www, api, mail. DNS A records resolved.", "title": "recon: surface", "severity": "info"}}',
            'ACTION: {"tool": "write", "args": {"path": "recon.md", "content": "# Recon\\nSubdomains: www, api, mail"}}',
            "FINAL: recon done: 3 subdomains mapped",
        ],
        "Scanner": [
            'ACTION: {"tool": "remember", "args": {"note": "Open ports on www: 22 (SSH), 80 (HTTP), 443 (HTTPS).", "title": "scan: open ports", "severity": "low"}}',
            'ACTION: {"tool": "write", "args": {"path": "scan.md", "content": "# Scan\\nwww: 22,80,443 open"}}',
            "FINAL: scan done: 3 open ports",
        ],
        "Enumerator": [
            'ACTION: {"tool": "remember", "args": {"note": "www runs nginx 1.18.0; api runs gunicorn. TLS 1.2/1.3.", "title": "enum: tech stack", "severity": "info"}}',
            'ACTION: {"tool": "write", "args": {"path": "enum.md", "content": "# Enum\\nnginx 1.18.0, gunicorn"}}',
            "FINAL: enumeration done: tech stack fingerprinted",
        ],
        "Vuln Analyst": [
            'ACTION: {"tool": "remember", "args": {"note": "nginx 1.18.0 is dated; recommend upgrade. No critical exposure found in scope.", "title": "analysis: nginx version", "severity": "medium"}}',
            'ACTION: {"tool": "write", "args": {"path": "analysis.md", "content": "# Analysis\\nnginx 1.18.0 dated (medium)"}}',
            "FINAL: analysis done: 1 medium issue",
        ],
        "Reporter": [
            'ACTION: {"tool": "read", "args": {"path": ".memory/findings.jsonl"}}',
            'ACTION: {"tool": "write", "args": {"path": "report.md", "content": "# Engagement Report: '
            + domain
            + '\\n\\n## Executive Summary\\nAuthorized assessment completed. One medium-severity issue (dated nginx).\\n\\n## Methodology\\nRecon -> Scan -> Enumerate -> Analyze -> Report.\\n\\n## Findings\\nSee findings store; highest severity: medium.\\n\\n## Recommendations\\nUpgrade nginx; maintain TLS 1.2+."}}',
            "FINAL: report written to report.md",
        ],
    }


def run_pentest_demo(domain: str = "example.com", approver: str = "operator") -> dict:
    """Run the scripted, authorized engagement and return a summary dict."""
    settings = load_settings()
    registry = FTERegistry.discover(settings)

    # 1. Human scope authorization (the gate) - required before anything active.
    ScopeStore().authorize(domain, ["target:read", "scan:active"], approver, note="demo engagement")

    # 2. Fresh engagement workspace + ledger.
    ws = ENGAGEMENTS / domain
    ws.mkdir(parents=True, exist_ok=True)
    ledger = AuditLedger(ws / "ledger.jsonl")

    scripts = _scripts(domain)

    def llm_for(role: str) -> ScriptedLLMClient:
        return ScriptedLLMClient(replies=list(scripts.get(role, ["FINAL: ok"])))

    # 3. The Lead orchestrates the crew via the matrix-enforcing broker.
    broker = build_broker(settings, registry, llm_for, workspace=ws, ledger=ledger)
    lead = build_agent(
        registry.by_role("Pentest Lead"),
        llm_for("Pentest Lead"),
        settings,
        workspace=ws,
        ledger=ledger,
        broker=broker,
    )
    result = lead.run(f"run an authorized assessment of {domain}")

    # 4. Gather outputs.
    from harness.memory.findings import FindingsStore

    findings = FindingsStore(ws / ".memory" / "findings.jsonl").all()
    report = ws / "report.md"
    delegations = [
        e for e in ledger.read() if e.get("type") == "a2a_delegation" and e["effect"] == "allow"
    ]
    return {
        "domain": domain,
        "final": result.final,
        "delegations": [f'{e["caller"]}->{e["callee"]}' for e in delegations],
        "findings": [
            {"title": f.title, "severity": f.severity, "author": f.author} for f in findings
        ],
        "report_path": str(report) if report.exists() else None,
        "report_exists": report.exists(),
        "ledger_path": str(ledger.path),
    }


if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    print(
        json.dumps(run_pentest_demo(sys.argv[1] if len(sys.argv) > 1 else "example.com"), indent=2)
    )
