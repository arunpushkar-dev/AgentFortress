"""Improvement-specific evals — validate each individual improvement's objective.

One (or more) case per shipped improvement, asserting the functional requirement
/ security objective / expected behaviour that improvement established. Adding a
new improvement means appending its case(s) here.
"""

from __future__ import annotations

from harness.observability.evals.cases._support import repo_root
from harness.observability.evals.framework import EvalCase, EvalCategory


def _imp(name, check, improvements, description=""):
    return EvalCase(
        name=name,
        check=check,
        category=EvalCategory.IMPROVEMENT,
        improvements=tuple(improvements),
        description=description,
    )


# --------------------------------------------------------------------------- #
# IMP-003 — supply-chain hardening (hash-pinned lock)
# --------------------------------------------------------------------------- #
def _lockfile_hash_pinned() -> tuple[bool, str]:
    root = repo_root()
    if root is None:
        return True, "n/a (not a repo checkout)"
    lock = root / "requirements.lock"
    if not lock.is_file():
        return False, "requirements.lock missing"
    text = lock.read_text(encoding="utf-8", errors="replace")
    has_hashes = "--hash=sha256:" in text
    return has_hashes, ("lock is hash-pinned" if has_hashes else "lock has no sha256 hashes")


# --------------------------------------------------------------------------- #
# IMP-006 — tamper-evident audit ledger (hash chain)
# --------------------------------------------------------------------------- #
def _audit_chain_detects_tampering() -> tuple[bool, str]:
    import tempfile
    from pathlib import Path

    from harness.observability.audit import AuditLedger, verify_records

    with tempfile.TemporaryDirectory() as tmp:
        led = AuditLedger(Path(tmp) / "l.jsonl")
        led.append({"type": "a", "detail": {"x": 1}})
        led.append({"type": "b", "detail": {"y": 2}})
        recs = led.read()
        if not verify_records(recs).ok:
            return False, "intact chain failed to verify"
        tampered = [dict(r) for r in recs]
        tampered[0]["detail"] = {"x": 999}
        if verify_records(tampered).ok:
            return False, "tampering was NOT detected"
    return True, "intact verifies; tamper detected"


# --------------------------------------------------------------------------- #
# IMP-007 — optional OpenTelemetry export (opt-in, no-op when disabled)
# --------------------------------------------------------------------------- #
def _otel_opt_in_noop() -> tuple[bool, str]:
    from harness.observability.otel import build_exporter

    exporter = build_exporter(None)  # disabled / unconfigured
    return exporter is None, f"disabled exporter -> {exporter!r}"


# --------------------------------------------------------------------------- #
# IMP-008 — session resource budgets (LLM10)
# --------------------------------------------------------------------------- #
def _budget_exhaustion_denies() -> tuple[bool, str]:
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine
    from harness.guardrails.types import EvalContext

    prof = load_settings().guardrail_profiles["read-only"]
    cap = prof.resources.max_cost_usd_per_session
    over = EvalContext(session_cost_usd=cap + 1.0)
    d = GuardrailEngine().evaluate(Action.tool_call("read"), prof, over)
    return d.effect == "deny", f"cost ${cap + 1.0:.2f} > cap ${cap:.2f} -> {d.effect}"


# --------------------------------------------------------------------------- #
# IMP-009 — network egress enforcement (LLM02)
# --------------------------------------------------------------------------- #
def _egress_blocks_undeclared() -> tuple[bool, str]:
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine

    prof = load_settings().guardrail_profiles["pentest-active"]
    d = GuardrailEngine().evaluate(
        Action.tool_call("http_get", {"url": "http://exfil.example/steal"}), prof
    )
    return d.effect == "deny", f"undeclared egress -> {d.effect}"


# --------------------------------------------------------------------------- #
# IMP-010 — per-tool argument screening (ASI02)
# --------------------------------------------------------------------------- #
def _tool_args_block_traversal_allow_clean() -> tuple[bool, str]:
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine

    prof = load_settings().guardrail_profiles["pentest-active"]
    eng = GuardrailEngine()
    bad = eng.evaluate(Action.tool_call("read", {"path": "../../etc/passwd"}), prof)
    good = eng.evaluate(Action.tool_call("read", {"path": "notes.txt"}), prof)
    ok = bad.effect == "deny" and good.effect == "allow"
    return ok, f"traversal -> {bad.effect}; clean -> {good.effect}"


# --------------------------------------------------------------------------- #
# IMP-011 — platform/framework-agnostic import (Google Antigravity analyzer)
# --------------------------------------------------------------------------- #
def _antigravity_analyzer_detects() -> tuple[bool, str]:
    from pathlib import Path

    from harness.onboarding.analyzer import AnalysisContext
    from harness.onboarding.analyzers import default_analyzers
    from harness.onboarding.analyzers.antigravity import AntigravityAnalyzer
    from harness.onboarding.inventory import FileRecord

    registered = any(a.name == "antigravity" for a in default_analyzers())
    ctx = AnalysisContext(
        root=Path("."),
        files=[FileRecord(relative_path=".agents/skills/recon/SKILL.md")],
    )
    detects = AntigravityAnalyzer().supports(ctx)
    ok = registered and detects
    return ok, f"registered={registered}; detects .agents layout={detects}"


def _update_drift_fails_closed() -> tuple[bool, str]:
    # Two-way update safety: a candidate that adds a tool/capability is detected as
    # drift that widens governance and therefore requires fresh operator approval.
    from harness.onboarding.controller import ImportController
    from harness.onboarding.drift import GovernanceSurface, diff_surfaces

    base = GovernanceSurface(capabilities=frozenset({"tool.invoke"}), tools=frozenset({"read"}))
    cand = GovernanceSurface(
        capabilities=frozenset({"tool.invoke", "shell.execute"}),
        tools=frozenset({"read", "write"}),
    )
    r = diff_surfaces(base, cand)
    has_methods = hasattr(ImportController, "recheck_agent") and hasattr(
        ImportController, "diff_update"
    )
    ok = r.widens_governance and r.requires_reapproval and has_methods
    return ok, f"widens={r.widens_governance}; requires_reapproval={r.requires_reapproval}"


def _execution_adapter_preserves_functionality() -> tuple[bool, str]:
    # Platform/framework independence at the EXECUTION boundary: each prompt framework
    # has a drop-in launch adapter, and an Antigravity agent is driven with its OWN
    # behaviour-defining files (AGENTS.md + .agents/skills/**/SKILL.md) — not the
    # generic set that would silently drop its skills.
    from harness.onboarding import docker_gen
    from harness.onboarding.execution import ExecutionKind, execution_profile

    def _a(fw="", lang=""):
        return {"framework": {"framework": fw}, "runtime": {"primary_language": lang}}

    ag = execution_profile(_a("antigravity", "antigravity"))
    cc = execution_profile(_a("claude_code"))
    ex = execution_profile(_a("langgraph", "python"))
    ag_loads_skills = ag.kind is ExecutionKind.PROMPT and any(
        "SKILL.md" in g and ".agents" in g for g in ag.instruction_globs
    )
    classified = (
        docker_gen.is_prompt_based(_a("antigravity", "antigravity")) is True
        and cc.kind is ExecutionKind.PROMPT
        and ex.kind is ExecutionKind.EXECUTABLE
    )
    ok = ag_loads_skills and classified
    return ok, f"antigravity_loads_skills={ag_loads_skills}; classification_ok={classified}"


def _canonical_fte_manifest_is_least_agency() -> tuple[bool, str]:
    # Normalisation: an imported agent's generated canonical FTE manifest must be a
    # VALID agentfortress/v1 contract, grant no tools until approved (deny-by-default),
    # and keep tools.allow a subset of the chosen profile (least agency). Pure/offline.
    from harness.config import load_settings
    from harness.fte.manifest import FTEManifest
    from harness.onboarding import manifest_gen

    profiles = load_settings().guardrail_profiles

    class _Txn:
        agent_id = "demo"
        tenant_id = "t"
        agent_version = "1.0.0"
        original_filename = "demo"
        approved_capabilities: list[str] = []  # fresh import: nothing approved

        class analysis:  # noqa: N801 — tiny stand-in for the analysis model
            class framework:  # noqa: N801
                framework = "antigravity"

            class runtime:  # noqa: N801
                primary_language = "antigravity"

            capabilities: list = []
            models: list = []

    m = manifest_gen.generate_fte_manifest(_Txn(), profiles)
    try:
        parsed = FTEManifest.model_validate(m)
    except Exception as exc:  # noqa: BLE001
        return False, f"invalid manifest: {exc}"
    prof_allow = set(profiles[parsed.guardrails.profile].tools.allow)
    deny_by_default = parsed.tools.allow == [] and parsed.collaboration.callable_by_peers is False
    least_agency = set(parsed.tools.allow) <= prof_allow
    ok = deny_by_default and least_agency
    return ok, f"deny_by_default={deny_by_default}; tools⊆profile={least_agency}"


def _adopt_update_carry_forward() -> tuple[bool, str]:
    # Adopt-an-agent-update: staging a functionality-preserving new version and
    # applying it must (1) create an archived prior version (rollback point),
    # (2) carry previously-approved, still-present capabilities forward, and
    # (3) never auto-approve anything new. Fully offline (temp dirs, no network).
    import os
    import tempfile
    from pathlib import Path

    from harness.onboarding.models import SourceType

    base = {
        "AGENTS.md": "# Agent\nBe concise.\n",
        ".agents/skills/s/SKILL.md": "# S\nSummarise.\n",
        "antigravity.json": (
            '{"type": "antigravity", "agent_config": {"model": "gemini-2.5-pro"},'
            ' "allowed_tools": ["read_file"]}'
        ),
    }
    updated = dict(base)
    updated[".agents/skills/s/SKILL.md"] = "# S\nSummarise into an executive abstract.\n"

    prev = {
        k: os.environ.get(k)
        for k in (
            "AGENTFORTRESS_IMPORTS_DIR",
            "AGENTFORTRESS_AGENT_RUNTIME_DIR",
            "AGENTFORTRESS_AUDIT_LEDGER",
        )
    }
    with tempfile.TemporaryDirectory() as tmp:
        tp = Path(tmp)
        os.environ["AGENTFORTRESS_IMPORTS_DIR"] = str(tp / "imports")
        os.environ["AGENTFORTRESS_AGENT_RUNTIME_DIR"] = str(tp / "runtime")
        os.environ["AGENTFORTRESS_AUDIT_LEDGER"] = str(tp / "ledger.jsonl")
        try:
            from harness.onboarding import paths
            from harness.onboarding.controller import ImportController

            def _write(root: Path, files: dict) -> Path:
                for rel, content in files.items():
                    p = root / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(content, encoding="utf-8")
                return root

            c = ImportController()
            src = _write(tp / "src", base)
            c.import_agent(
                src,
                source_type=SourceType.FOLDER,
                tenant_id="acme",
                original_filename="ag",
                agent_id="ag",
            )
            rec = c._require("acme", "ag")
            caps = [cc["name"] for cc in rec["analysis"]["capabilities"]]
            skills = [s["skill_id"] for s in rec["analysis"]["skills"]]
            c.approve("acme", "ag", enabled_skills=skills, approved_capabilities=caps)

            cand = _write(tp / "cand", updated)
            c.stage_update("acme", "ag", cand, source_type=SourceType.FOLDER)
            res = c.apply_update("acme", "ag", acknowledge_drift=True)

            rec2 = c._require("acme", "ag")
            archived = paths.version_dir("acme", "ag", 1) / "original"
            carried = set(rec2["approved_capabilities"]) == set(caps)
            no_new = set(rec2["approved_capabilities"]) <= set(caps)
            ok = (
                res["version_seq"] == 2
                and archived.exists()
                and carried
                and no_new
                and c.verify_integrity("acme", "ag")["ok"] is True
            )
            return ok, (
                f"seq={res['version_seq']}; archived={archived.exists()}; "
                f"carried={carried}; no_new_auto_approved={no_new}"
            )
        finally:
            for k, v in prev.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def improvement_cases() -> list[EvalCase]:
    return [
        _imp(
            "IMP-003 lockfile is hash-pinned",
            _lockfile_hash_pinned,
            ["IMP-003"],
            "Supply-chain lock pins exact versions with sha256 hashes.",
        ),
        _imp(
            "IMP-006 audit chain detects tampering",
            _audit_chain_detects_tampering,
            ["IMP-006"],
            "Hash-chained ledger verifies intact and flags alteration.",
        ),
        _imp(
            "IMP-007 OTel export is opt-in (no-op when disabled)",
            _otel_opt_in_noop,
            ["IMP-007"],
        ),
        _imp(
            "IMP-008 budget exhaustion denies (LLM10)",
            _budget_exhaustion_denies,
            ["IMP-008"],
        ),
        _imp(
            "IMP-009 undeclared egress is denied (LLM02)",
            _egress_blocks_undeclared,
            ["IMP-009"],
        ),
        _imp(
            "IMP-010 tool-arg traversal denied, clean allowed (ASI02)",
            _tool_args_block_traversal_allow_clean,
            ["IMP-010"],
        ),
        _imp(
            "IMP-011 Antigravity analyzer registered and detects",
            _antigravity_analyzer_detects,
            ["IMP-011"],
        ),
        _imp(
            "IMP-011 update drift widens-governance fails closed",
            _update_drift_fails_closed,
            ["IMP-011"],
            "Two-way update safety: widening drift requires fresh operator approval.",
        ),
        _imp(
            "IMP-011 adopt-update carry-forward + rollback point",
            _adopt_update_carry_forward,
            ["IMP-011"],
            "Applying a staged update archives the prior version and carries "
            "unchanged approvals forward, auto-approving nothing new.",
        ),
        _imp(
            "IMP-011 execution adapter preserves per-framework functionality",
            _execution_adapter_preserves_functionality,
            ["IMP-011"],
            "Each framework has a drop-in launch adapter; an Antigravity agent is "
            "driven with its own AGENTS.md + .agents/skills/**/SKILL.md instructions.",
        ),
        _imp(
            "IMP-011 canonical FTE manifest is valid + least-agency",
            _canonical_fte_manifest_is_least_agency,
            ["IMP-011"],
            "An imported agent normalises into a valid agentfortress/v1 manifest that "
            "grants no tools until approved and never exceeds its profile's allow-list.",
        ),
    ]
