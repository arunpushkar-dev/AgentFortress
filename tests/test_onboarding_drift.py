"""Capability-drift detection — two-way update safety (IMP-011). Fully offline.

Exercises the drift engine (`harness/onboarding/drift.py`) and the read-only
controller methods `recheck_agent` (fortress-update direction) and `diff_update`
(agent-update direction). The sealed source and persisted record must never change,
and drift that widens governance must be reported as requiring re-approval.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.onboarding import paths
from harness.onboarding.controller import ImportController, ImportError_
from harness.onboarding.drift import GovernanceSurface, diff_surfaces
from harness.onboarding.integrity import compute_integrity
from harness.onboarding.models import SourceType


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_IMPORTS_DIR", str(tmp_path / "imports"))
    monkeypatch.setenv("AGENTFORTRESS_AGENT_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("AGENTFORTRESS_AUDIT_LEDGER", str(tmp_path / "ledger.jsonl"))


def _make(root: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


ANTIGRAVITY = {
    "AGENTS.md": "# Agent\nBe concise and cite sources.\n",
    ".agents/skills/summarize/SKILL.md": "# Summarize\nSummarise documents into bullets.\n",
    "antigravity.json": (
        "{\n"
        '  "type": "antigravity",\n'
        '  "agent_config": {"model": "gemini-2.5-pro"},\n'
        '  "allowed_tools": ["read_file", "run_command"],\n'
        '  "environment": {"network": {"allowlist": ["api.example.com"]}}\n'
        "}\n"
    ),
}

# An "updated" version that WIDENS governance: adds a tool and a network destination.
ANTIGRAVITY_WIDER = dict(ANTIGRAVITY)
ANTIGRAVITY_WIDER["antigravity.json"] = (
    "{\n"
    '  "type": "antigravity",\n'
    '  "agent_config": {"model": "gemini-2.5-pro"},\n'
    '  "allowed_tools": ["read_file", "run_command", "write_file"],\n'
    '  "environment": {"network": {"allowlist": ["api.example.com", "files.example.net"]}}\n'
    "}\n"
)


def _import(files: dict[str, str], name: str):
    src = Path(paths.imports_root()).parent / f"src_{name}"
    _make(src, files)
    c = ImportController()
    txn = c.import_agent(
        src, source_type=SourceType.FOLDER, tenant_id="acme", original_filename=name, agent_id=name
    )
    return c, txn


def _candidate_dir(files: dict[str, str], name: str) -> Path:
    return _make(Path(paths.imports_root()).parent / f"cand_{name}", files)


# --------------------------------------------------------------------------- #
# drift engine (pure)
# --------------------------------------------------------------------------- #
def test_diff_surfaces_detects_widening_and_narrowing():
    base = GovernanceSurface(
        capabilities=frozenset({"tool.invoke"}),
        tools=frozenset({"a", "b"}),
        network=frozenset({"api.example.com"}),
        skills={"s1": "h1"},
    )
    cand = GovernanceSurface(
        capabilities=frozenset({"tool.invoke", "shell.execute"}),
        tools=frozenset({"a", "c"}),  # +c, -b
        network=frozenset({"api.example.com", "evil.net"}),  # +evil.net
        skills={"s1": "h2"},  # changed hash
    )
    r = diff_surfaces(base, cand, agent_id="x", tenant_id="t")
    assert r.added_capabilities == ["shell.execute"]
    assert r.added_tools == ["c"] and r.removed_tools == ["b"]
    assert r.added_network == ["evil.net"]
    assert r.changed_skills == ["s1"]
    assert r.has_drift and r.widens_governance and r.requires_reapproval


def test_diff_surfaces_no_change_is_no_drift():
    s = GovernanceSurface(tools=frozenset({"a"}), skills={"s1": "h1"})
    r = diff_surfaces(s, s)
    assert not r.has_drift and not r.widens_governance and not r.requires_reapproval


# --------------------------------------------------------------------------- #
# fortress-update direction: recheck the sealed source with current analyzers
# --------------------------------------------------------------------------- #
def test_recheck_same_source_reports_no_drift():
    c, txn = _import(ANTIGRAVITY, "ag")
    rep = c.recheck_agent("acme", txn.agent_id)
    assert rep["direction"] == "fortress-recheck"
    assert rep["has_drift"] is False
    assert rep["widens_governance"] is False


# --------------------------------------------------------------------------- #
# agent-update direction: diff a candidate new version vs the sealed baseline
# --------------------------------------------------------------------------- #
def test_diff_update_identical_source_no_drift():
    c, txn = _import(ANTIGRAVITY, "ag")
    cand = _candidate_dir(ANTIGRAVITY, "ag_same")
    rep = c.diff_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    assert rep["direction"] == "agent-update"
    assert rep["has_drift"] is False


def test_diff_update_widening_requires_reapproval():
    c, txn = _import(ANTIGRAVITY, "ag")
    cand = _candidate_dir(ANTIGRAVITY_WIDER, "ag_wider")
    rep = c.diff_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    assert "antigravity:write_file" in rep["added_tools"]
    assert "files.example.net" in rep["added_network"]
    assert rep["widens_governance"] is True
    assert rep["requires_reapproval"] is True


def test_diff_update_never_touches_sealed_source_or_record():
    c, txn = _import(ANTIGRAVITY, "ag")
    sealed = paths.original_dir("acme", txn.agent_id)
    sealed_before = compute_integrity(sealed).agent_package_hash
    rec_before = paths.record_path("acme", txn.agent_id).read_text(encoding="utf-8")

    cand = _candidate_dir(ANTIGRAVITY_WIDER, "ag_wider2")
    c.diff_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)

    assert compute_integrity(sealed).agent_package_hash == sealed_before  # immutable
    assert paths.record_path("acme", txn.agent_id).read_text(encoding="utf-8") == rec_before
    assert c.verify_integrity("acme", txn.agent_id)["ok"] is True


def test_drift_is_audited():
    c, txn = _import(ANTIGRAVITY, "ag")
    cand = _candidate_dir(ANTIGRAVITY_WIDER, "ag_wider3")
    c.diff_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    from harness.observability.audit import AuditLedger

    events = [e.get("event") for e in AuditLedger().read()]
    assert "update_drift_detected" in events


# --------------------------------------------------------------------------- #
# adopt an agent update: stage -> review -> apply (+ carry-forward + rollback)
# --------------------------------------------------------------------------- #
# A functionality-preserving update: same tools/network, changed skill CONTENT only.
ANTIGRAVITY_SAME_SURFACE = dict(ANTIGRAVITY)
ANTIGRAVITY_SAME_SURFACE[".agents/skills/summarize/SKILL.md"] = (
    "# Summarize\nSummarise documents into a crisp executive abstract.\n"  # different bytes
)


def _approve_all(c, agent_id, rec_or_txn):
    # approve every detected capability + enable every detected skill on the live version
    rec = c._require("acme", agent_id)
    caps = [cc["name"] for cc in rec["analysis"]["capabilities"]]
    skills = [s["skill_id"] for s in rec["analysis"]["skills"]]
    c.approve("acme", agent_id, enabled_skills=skills, approved_capabilities=caps)
    return caps, skills


def test_apply_widening_refused_without_acknowledgement():
    c, txn = _import(ANTIGRAVITY, "ag")
    _approve_all(c, txn.agent_id, txn)
    cand = _candidate_dir(ANTIGRAVITY_WIDER, "stage_w")
    staged = c.stage_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    assert staged["drift"]["widens_governance"] is True
    with pytest.raises(ImportError_):
        c.apply_update("acme", txn.agent_id)  # no acknowledge_drift -> fail-closed


def test_apply_widening_with_ack_denies_new_by_default():
    c, txn = _import(ANTIGRAVITY, "ag")
    caps, _ = _approve_all(c, txn.agent_id, txn)
    cand = _candidate_dir(ANTIGRAVITY_WIDER, "stage_w2")
    c.stage_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    res = c.apply_update("acme", txn.agent_id, acknowledge_drift=True)
    assert res["version_seq"] == 2
    rec = c._require("acme", txn.agent_id)
    # the new tool (antigravity:write_file) appears but is NOT auto-approved;
    # previously-approved, still-present capabilities carry forward.
    assert "antigravity:write_file" in {t["name"] for t in rec["analysis"]["tools"]}
    assert set(rec["approved_capabilities"]) <= set(caps)  # nothing new auto-approved


def test_apply_preserves_unchanged_approvals():
    c, txn = _import(ANTIGRAVITY, "ag")
    caps, skills = _approve_all(c, txn.agent_id, txn)
    cand = _candidate_dir(ANTIGRAVITY_SAME_SURFACE, "stage_same")
    staged = c.stage_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    # same authority surface (a skill's content changed) -> may have drift, not widening
    res = c.apply_update("acme", txn.agent_id, acknowledge_drift=True)
    rec = c._require("acme", txn.agent_id)
    assert res["version_seq"] == 2
    assert set(rec["approved_capabilities"]) == set(caps)  # unchanged caps carried forward
    assert staged["drift"]["direction"] == "agent-update"


def test_apply_archives_prior_version_immutably_and_rolls_back():
    c, txn = _import(ANTIGRAVITY, "ag")
    _approve_all(c, txn.agent_id, txn)
    v1_hash = compute_integrity(paths.original_dir("acme", txn.agent_id)).agent_package_hash

    cand = _candidate_dir(ANTIGRAVITY_WIDER, "stage_roll")
    c.stage_update("acme", txn.agent_id, cand, source_type=SourceType.FOLDER)
    c.apply_update("acme", txn.agent_id, acknowledge_drift=True)

    # v1 archived read-only and byte-identical; live is now v2
    archived = paths.version_dir("acme", txn.agent_id, 1) / "original"
    assert compute_integrity(archived).agent_package_hash == v1_hash
    assert c.verify_integrity("acme", txn.agent_id)["ok"] is True  # new live seals cleanly

    vers = c.list_versions("acme", txn.agent_id)["versions"]
    assert {v["seq"] for v in vers} == {1, 2}

    # rollback to v1 -> live source matches the original v1 bytes again
    c.rollback("acme", txn.agent_id, 1)
    assert compute_integrity(paths.original_dir("acme", txn.agent_id)).agent_package_hash == v1_hash
    events = None
    from harness.observability.audit import AuditLedger

    events = [e.get("event") for e in AuditLedger().read()]
    assert "update_applied" in events and "update_rolled_back" in events
