"""Platform/framework-agnostic import — interoperability & regression harness (IMP-011).

The standing guard for the **Platform & Framework Independence** invariant
(PROTOCOL §16a): a representative agent from each supported platform/framework must
import cleanly, be correctly detected, keep its source **byte-identical** across the
whole lifecycle (functionality preservation — the fortress governs *around* the agent,
never modifies it), and yield **deny-by-default** governance. Adding a platform must be
a drop-in analyzer (no `harness/` change).

This suite re-runs on every change: a fortress edit that breaks any framework fixture
fails here (fortress-update safety). Fully offline — no network, no keys, no Docker;
the imported source is never executed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.onboarding import paths
from harness.onboarding.analyzers import default_analyzers
from harness.onboarding.controller import ImportController
from harness.onboarding.integrity import compute_integrity
from harness.onboarding.models import ImportStatus, SourceType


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


def _import(files: dict[str, str], name: str):
    src = Path(paths.imports_root()).parent / f"src_{name}"
    _make(src, files)
    c = ImportController()
    txn = c.import_agent(
        src, source_type=SourceType.FOLDER, tenant_id="acme", original_filename=name, agent_id=name
    )
    return c, txn, src


# --------------------------------------------------------------------------- #
# Representative fixture agent per framework (minimal, but exercises detection)
# --------------------------------------------------------------------------- #
LANGGRAPH = {
    "agent.py": (
        "from langgraph.graph import StateGraph\n"
        "from openai import OpenAI\n"
        "import os\n"
        "client = OpenAI(api_key=os.environ['OPENAI_API_KEY'])\n"
        "MODEL = 'gpt-4o-mini'\n"
        "graph = StateGraph(dict)\n"
    ),
    "langgraph.json": (
        '{\n  "dependencies": ["."],\n  "graphs": {"agent": "./agent.py:graph"},\n'
        '  "env": "./.env",\n  "python_version": "3.11"\n}\n'
    ),
    "requirements.txt": "langgraph>=0.2\nopenai>=1.0\n",
    "README.md": "# LangGraph agent\n",
}

CLAUDE_CODE = {
    "CLAUDE.md": "# Project\nYou are a helpful code reviewer.\n",
    ".claude/agents/reviewer.md": (
        "---\nname: reviewer\ndescription: reviews code\ntools: [read, edit]\nmodel: sonnet\n---\n"
        "Review the diff for bugs.\n"
    ),
    ".claude/commands/lint.md": "Run the linter and summarise failures.\n",
}

CODEX = {
    "AGENTS.md": "# Agent\nBuild and test before committing.\n",
    ".codex/config.toml": (
        'model = "gpt-4o"\nmodel_provider = "openai"\n'
        'approval_policy = "never"\nsandbox_mode = "workspace-write"\n'
    ),
    ".codex/prompts/review.md": "Review the staged changes.\n",
}

ANTIGRAVITY = {
    "AGENTS.md": "# Agent\nBe concise and cite sources.\n",
    ".agents/skills/summarize/SKILL.md": "# Summarize\nSummarise long documents into bullet points.\n",
    "antigravity.json": (
        "{\n"
        '  "type": "antigravity",\n'
        '  "base_agent": "antigravity-preview",\n'
        '  "agent_config": {"model": "gemini-2.5-pro", "max_total_tokens": 100000},\n'
        '  "allowed_tools": ["read_file", "run_command"],\n'
        '  "environment": {"network": {"allowlist": ["api.example.com"]}}\n'
        "}\n"
    ),
}

FRAMEWORKS = [
    ("langgraph", LANGGRAPH),
    ("claude_code", CLAUDE_CODE),
    ("codex", CODEX),
    ("antigravity", ANTIGRAVITY),
]


def _inventory_nonempty(a) -> bool:
    return bool(a.capabilities or a.tools or a.models or a.skills or a.subagents)


@pytest.mark.parametrize("expected,files", FRAMEWORKS, ids=[f[0] for f in FRAMEWORKS])
def test_framework_imports_and_is_detected(expected, files):
    _c, txn, _src = _import(files, expected)
    assert txn.status == ImportStatus.REVIEW_REQUIRED
    assert txn.analysis.framework.framework == expected
    assert _inventory_nonempty(txn.analysis)  # something was understood about the agent


@pytest.mark.parametrize("expected,files", FRAMEWORKS, ids=[f[0] for f in FRAMEWORKS])
def test_framework_source_immutable_and_deny_by_default(expected, files):
    c, txn, src = _import(files, expected)
    sealed = paths.original_dir("acme", txn.agent_id)
    sealed_before = compute_integrity(sealed).agent_package_hash
    src_before = compute_integrity(src).agent_package_hash

    # Full lifecycle: approving/governing the agent must never touch its bytes.
    c.approve("acme", txn.agent_id, enabled_skills=[], approved_capabilities=[])

    assert compute_integrity(sealed).agent_package_hash == sealed_before  # sealed copy untouched
    assert compute_integrity(src).agent_package_hash == src_before  # original upload untouched

    cfg = c.generated_config("acme", txn.agent_id)
    assert cfg["network-policy.yaml"]["network"]["default"] == "deny"
    assert cfg["tool-policy.yaml"]["tools"]["approved_capabilities"] == []


@pytest.mark.parametrize("expected,files", FRAMEWORKS, ids=[f[0] for f in FRAMEWORKS])
def test_framework_recheck_is_stable(expected, files):
    # Fortress-update safety (two-way update diffing, IMP-011): re-analysing the sealed
    # source with the current analyzers must reproduce the baseline — no drift — so a
    # fortress/analyzer change that would silently widen or narrow governance is caught.
    c, txn, _src = _import(files, expected)
    rep = c.recheck_agent("acme", txn.agent_id)
    assert rep["direction"] == "fortress-recheck"
    assert rep["has_drift"] is False, rep
    assert rep["widens_governance"] is False


@pytest.mark.parametrize("expected,files", FRAMEWORKS, ids=[f[0] for f in FRAMEWORKS])
def test_framework_has_functionality_preserving_execution_plan(expected, files):
    # Detection says WHAT the agent is; the execution adapter says HOW to run it
    # preserving behaviour (IMP-011). Every framework must yield a coherent launch
    # plan, and a prompt agent's instruction globs must actually match files in its
    # sealed source — otherwise the fortress would drive it with the wrong (or no)
    # instructions and silently degrade it.
    from harness.onboarding.execution import ExecutionKind, execution_profile

    c, txn, _src = _import(files, expected)
    rec = c._require("acme", txn.agent_id)
    prof = execution_profile(rec["analysis"])

    if expected == "langgraph":
        assert prof.kind is ExecutionKind.EXECUTABLE  # a runnable python program
        return
    # claude_code / codex / antigravity are prompt agents
    assert prof.kind is ExecutionKind.PROMPT and prof.instruction_globs
    sealed = paths.original_dir("acme", txn.agent_id)
    matched = [str(p) for g in prof.instruction_globs for p in sealed.glob(g)]
    assert matched, f"{expected}: no instruction files matched {prof.instruction_globs}"
    if expected == "antigravity":
        # the distinctive check: its behaviour-defining skills are loaded, not dropped
        assert any("SKILL.md" in m for m in matched)


def test_every_named_platform_has_a_dropin_analyzer():
    # The platforms the invariant (PROTOCOL §16a) names explicitly are each covered by a
    # drop-in analyzer; langgraph/langchain are covered by the generic FrameworkAnalyzer
    # (proven by the parametrized import test above).
    names = {a.name for a in default_analyzers()}
    assert {"claude_code", "codex", "antigravity", "framework"} <= names


# --------------------------------------------------------------------------- #
# Google Antigravity analyzer — detail (the new platform this slice adds)
# --------------------------------------------------------------------------- #
def test_antigravity_manifest_detail():
    _c, txn, _ = _import(ANTIGRAVITY, "antigravity")
    a = txn.analysis
    assert a.framework.framework == "antigravity"
    assert any(s.skill_type == "antigravity_skill" for s in a.skills)
    assert any(m.provider == "google" and m.model == "gemini-2.5-pro" for m in a.models)
    assert any(t.name.startswith("antigravity:") for t in a.tools)
    assert any(n.destination == "api.example.com" for n in a.network)


def test_antigravity_wildcard_tools_flagged():
    files = dict(ANTIGRAVITY)
    files["antigravity.json"] = (
        '{"type": "antigravity", "agent_config": {"model": "gemini-2.5-pro"}, '
        '"allowed_tools": ["*"], "environment": {"network": "disabled"}}\n'
    )
    _c, txn, _ = _import(files, "antigravity")
    codes = {f.code for f in txn.analysis.security_findings}
    assert "ANTIGRAVITY_WILDCARD_TOOLS" in codes


def test_antigravity_missing_egress_policy_flagged():
    files = dict(ANTIGRAVITY)
    files["antigravity.json"] = (
        '{"type": "antigravity", "agent_config": {"model": "gemini-2.5-pro"}, '
        '"allowed_tools": ["read_file"]}\n'  # no environment.network
    )
    _c, txn, _ = _import(files, "antigravity")
    codes = {f.code for f in txn.analysis.security_findings}
    assert "ANTIGRAVITY_NO_EGRESS_POLICY" in codes
