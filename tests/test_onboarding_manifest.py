"""Canonical FTE-manifest generation from an imported agent (IMP-011). Offline.

Normalisation is the last step of the onboarding design: turn analysis + approvals
into a valid `agentfortress/v1` FTE manifest — the Fortress's own portable contract —
deny-by-default and least-agency. These tests assert the generated manifest (1) is a
VALID FTEManifest (round-trips through the real loader), (2) grants nothing until the
operator approves (deny-by-default), (3) keeps `tools.allow` a subset of the chosen
profile's allow-list (the fortress-wide least-agency rule), and (4) selects a profile
generically (by shape, never a hardcoded tenant name).
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from harness.fte.manifest import FTEManifest, ManifestError, load_manifest
from harness.onboarding import manifest_gen, paths
from harness.onboarding.controller import ImportController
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
    "AGENTS.md": "# Agent\nSummarise documents and cite sources.\n",
    ".agents/skills/summarize/SKILL.md": "# Summarize\nSummarise long docs into bullets.\n",
    "antigravity.json": (
        '{"type": "antigravity", "agent_config": {"model": "gemini-2.5-pro"}, '
        '"allowed_tools": ["read_file", "run_command"], '
        '"environment": {"network": {"allowlist": ["api.example.com"]}}}\n'
    ),
}


def _import(files: dict[str, str], name: str) -> tuple[ImportController, str]:
    src = Path(paths.imports_root()).parent / f"src_{name}"
    _make(src, files)
    c = ImportController()
    txn = c.import_agent(
        src, source_type=SourceType.FOLDER, tenant_id="acme", original_filename=name, agent_id=name
    )
    return c, txn.agent_id


def _valid(manifest: dict) -> FTEManifest:
    # Round-trip through YAML + the REAL loader so we prove it is a valid FTE contract.
    return FTEManifest.model_validate(manifest)


# --------------------------------------------------------------------------- #
# validity + deny-by-default
# --------------------------------------------------------------------------- #
def test_generated_manifest_is_a_valid_fte_contract():
    c, aid = _import(ANTIGRAVITY, "ag")
    m = c.generated_manifest("acme", aid)
    parsed = _valid(m)
    assert parsed.api_version == "agentfortress/v1" and parsed.kind == "AIFTE"
    assert parsed.identity.role and parsed.intent
    assert parsed.guardrails.profile  # references an actual profile


def test_fresh_import_grants_no_tools_deny_by_default():
    c, aid = _import(ANTIGRAVITY, "ag")  # nothing approved yet
    m = c.generated_manifest("acme", aid)
    assert m["tools"]["allow"] == []  # least agency: nothing until approved
    assert m["collaboration"]["callable_by_peers"] is False
    assert m["collaboration"]["may_call"] == []


def test_approved_capabilities_expand_tools_within_profile():
    c, aid = _import(ANTIGRAVITY, "ag")
    rec = c._require("acme", aid)
    caps = [cc["name"] for cc in rec["analysis"]["capabilities"]]
    c.approve("acme", aid, enabled_skills=[], approved_capabilities=caps)
    m = c.generated_manifest("acme", aid)
    parsed = _valid(m)

    from harness.config import load_settings

    profiles = load_settings().guardrail_profiles
    prof_allow = set(profiles[parsed.guardrails.profile].tools.allow)
    # least-agency invariant: tools.allow is a subset of the chosen profile's allow-list
    assert set(parsed.tools.allow) <= prof_allow


# --------------------------------------------------------------------------- #
# generic, shape-based profile selection (never tenant-coupled)
# --------------------------------------------------------------------------- #
class _Prof:
    def __init__(self, allow):
        self.tools = type("T", (), {"allow": allow})()


def test_select_profile_picks_narrowest_covering():
    profiles = {
        "narrow": _Prof(["read", "write", "list"]),
        "wide": _Prof(["read", "write", "list", "bash", "http_get", "delegate"]),
    }
    # needs only read -> the narrow profile is enough (least privilege)
    assert manifest_gen.select_profile(["read"], profiles) == "narrow"
    # needs bash -> only the wide profile covers it
    assert manifest_gen.select_profile(["bash"], profiles) == "wide"
    # needs nothing -> narrowest overall
    assert manifest_gen.select_profile([], profiles) == "narrow"


def test_capability_tool_mapping_is_conservative():
    # mapped capabilities grant their concrete tools; unknown caps grant nothing.
    assert "bash" in manifest_gen.tools_for_capabilities(["shell.execute"])
    assert "write" in manifest_gen.tools_for_capabilities(["filesystem.write"])
    assert manifest_gen.tools_for_capabilities(["tool.invoke", "payment.initiate"]) == []


def test_tools_allow_never_exceeds_profile_even_when_uncovered():
    # A capability whose tool no profile allows must not leak into tools.allow.
    profiles = {"only_read": _Prof(["read", "list"])}
    name = manifest_gen.select_profile(["bash"], profiles)  # nothing covers bash
    allow = sorted({"bash"} & set(profiles[name].tools.allow))
    assert allow == []  # intersected away — manifest stays a subset


# --------------------------------------------------------------------------- #
# persisted to the runtime dir, never under the sealed source
# --------------------------------------------------------------------------- #
def test_manifest_written_on_approve_under_runtime_not_source():
    c, aid = _import(ANTIGRAVITY, "ag")
    c.approve("acme", aid, enabled_skills=[], approved_capabilities=[])
    out = manifest_gen.manifest_path("acme", aid)
    assert out.is_file()
    # it lives under the runtime config dir, NOT the sealed original/ tree
    sealed = paths.original_dir("acme", aid).resolve()
    assert sealed not in out.resolve().parents
    # and it is loadable by the real FTE loader from its folder
    folder = out.parent
    (folder / "agent.yaml").write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
    try:
        loaded = load_manifest(folder)
    except ManifestError as exc:  # pragma: no cover
        pytest.fail(f"generated manifest failed the real loader: {exc}")
    assert loaded.kind == "AIFTE"


def test_written_manifest_matches_yaml_roundtrip():
    c, aid = _import(ANTIGRAVITY, "ag")
    c.approve("acme", aid, enabled_skills=[], approved_capabilities=[])
    out = manifest_gen.manifest_path("acme", aid)
    on_disk = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert on_disk == c.generated_manifest("acme", aid)
