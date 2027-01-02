"""Import Controller — orchestrates the quarantine→analyze→review→validate flow.

This is the one place that wires the subsystems together. The static pipeline runs
WITHOUT executing imported code: quarantine (sealed read-only copy) → integrity →
inventory → static analyzers → capability graph → deterministic risk → persisted
record awaiting review. Approval records the operator's authorization (enabled
skills, approved capabilities) and generates the external Fortress config; it never
touches the sealed source. Validation runs conformance (+ the sandbox hook).

Nothing here modifies the imported agent. The sealed ``original/`` tree is only
ever read; everything generated lands under the separate runtime dir.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from harness.observability.audit import AuditLedger
from harness.onboarding import paths
from harness.onboarding.analyzer import AnalysisContext, run_analyzers
from harness.onboarding.analyzers import DEFAULT_ANALYZERS
from harness.onboarding.archive import copy_tree, extract_zip
from harness.onboarding.audit import OnboardingAudit
from harness.onboarding.capability_graph import build_graph
from harness.onboarding.config_gen import generate_config, write_config
from harness.onboarding.conformance import NullSandboxValidator, SandboxValidator
from harness.onboarding.integrity import compute_integrity
from harness.onboarding.inventory import build_inventory
from harness.onboarding.models import (
    ImportStatus,
    ImportTransaction,
    SkillState,
    SourceType,
)
from harness.onboarding.registry import AgentRegistry
from harness.onboarding.risk import assess


class ImportError_(RuntimeError):
    """User-facing import error (friendly message, no stack trace leakage)."""


def _slug(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(name).stem).strip("-").lower() or "agent"
    return f"{base}-{uuid.uuid4().hex[:8]}"


class ImportController:
    def __init__(
        self,
        ledger: AuditLedger | None = None,
        *,
        analyzers=None,
        sandbox: SandboxValidator | None = None,
    ) -> None:
        self.registry = AgentRegistry()
        self.analyzers = analyzers or DEFAULT_ANALYZERS
        self.sandbox = sandbox or NullSandboxValidator()
        self._ledger = ledger or AuditLedger()

    # ------------------------------------------------------------------ #
    # import + static analysis (no code execution)
    # ------------------------------------------------------------------ #
    def import_agent(
        self,
        source: str | Path,
        *,
        source_type: SourceType,
        tenant_id: str,
        submitted_by: str = "operator",
        original_filename: str = "",
        repository_reference: str = "",
        agent_id: str | None = None,
    ) -> ImportTransaction:
        paths.validate_id(tenant_id, kind="tenant_id")
        agent_id = paths.validate_id(
            agent_id or _slug(original_filename or str(source)), kind="agent_id"
        )
        audit = OnboardingAudit(self._ledger)

        original = paths.original_dir(tenant_id, agent_id)
        if original.exists() and any(original.iterdir()):
            raise ImportError_(f"agent '{agent_id}' already exists for this tenant")

        # 1) QUARANTINE — seal an immutable copy; never execute the source.
        self._quarantine(source, source_type, original)
        audit.emit(
            "agent_uploaded", tenant_id=tenant_id, agent_id=agent_id, source_type=str(source_type)
        )

        txn = ImportTransaction(
            import_id=uuid.uuid4().hex,
            agent_id=agent_id,
            tenant_id=tenant_id,
            source_type=source_type,
            submitted_by=submitted_by,
            original_filename=original_filename,
            repository_reference=repository_reference,
            status=ImportStatus.QUARANTINED,
        )
        self._set_status(txn, ImportStatus.QUARANTINED)

        # 2) INTEGRITY — hash + seal.
        txn.integrity = compute_integrity(original)
        audit.emit(
            "integrity_verified",
            tenant_id=tenant_id,
            agent_id=agent_id,
            file_count=txn.integrity.file_count,
            package_hash=txn.integrity.agent_package_hash[:12],
        )

        # 3) INVENTORY.
        self._set_status(txn, ImportStatus.INVENTORY_RUNNING)
        txn.inventory = build_inventory(original, txn.integrity.file_hashes)

        # 4) STATIC ANALYSIS (read-only).
        self._set_status(txn, ImportStatus.ANALYSIS_RUNNING)
        audit.emit("analysis_started", tenant_id=tenant_id, agent_id=agent_id)
        analysis = self._analyze(original, agent_id, file_hashes=txn.integrity.file_hashes)
        txn.analysis = analysis

        # detection != authorization / presence != enablement: nothing auto-granted.
        txn.enabled_skills = []
        txn.approved_capabilities = []
        txn.denied_capabilities = sorted({c.name for c in analysis.capabilities})

        for s in analysis.skills:
            audit.emit(
                "skill_detected",
                tenant_id=tenant_id,
                agent_id=agent_id,
                skill_id=s.skill_id,
                risk=str(s.risk_level),
            )
        for sa in analysis.subagents:
            audit.emit(
                "subagent_detected", tenant_id=tenant_id, agent_id=agent_id, subagent=sa.subagent_id
            )
        audit.emit(
            "capability_detected",
            tenant_id=tenant_id,
            agent_id=agent_id,
            count=len(analysis.capabilities),
        )
        audit.emit(
            "risk_classification_generated",
            tenant_id=tenant_id,
            agent_id=agent_id,
            level=str(analysis.risk.level),
        )
        audit.emit("analysis_completed", tenant_id=tenant_id, agent_id=agent_id)

        # Generate this agent's OWN Docker configuration at import time (into the
        # runtime dir, never the sealed source), so it runs in its own container.
        try:
            from harness.onboarding.docker_gen import write_docker_config

            write_docker_config(
                tenant_id,
                agent_id,
                {
                    "framework": {"framework": analysis.framework.framework},
                    "runtime": {"primary_language": analysis.runtime.primary_language},
                },
            )
        except Exception:  # noqa: BLE001 — docker config is best-effort, never blocks import
            pass

        self._set_status(txn, ImportStatus.ANALYSIS_COMPLETE)
        self._set_status(txn, ImportStatus.REVIEW_REQUIRED)
        self.registry.save(txn)
        return txn

    # ------------------------------------------------------------------ #
    # review decisions (operate on the persisted record; never on source)
    # ------------------------------------------------------------------ #
    def set_skill_state(
        self, tenant_id: str, agent_id: str, skill_id: str, *, enable: bool, actor: str = "operator"
    ) -> dict:
        rec = self._require(tenant_id, agent_id)
        skills = {s["skill_id"] for s in rec["analysis"]["skills"]}
        if skill_id not in skills:
            raise ImportError_(f"no skill '{skill_id}' in this agent")
        enabled = set(rec.get("enabled_skills", []))
        enabled.add(skill_id) if enable else enabled.discard(skill_id)
        rec["enabled_skills"] = sorted(enabled)
        # reflect the state label on the skill entry WITHOUT touching skill files
        for s in rec["analysis"]["skills"]:
            if s["skill_id"] == skill_id:
                s["state"] = str(SkillState.ENABLED if enable else SkillState.DISABLED)
        self.registry.save_dict(rec)
        OnboardingAudit(self._ledger).emit(
            "skill_enabled" if enable else "skill_disabled",
            tenant_id=tenant_id,
            agent_id=agent_id,
            skill_id=skill_id,
            actor=actor,
        )
        return rec

    def set_capability(
        self,
        tenant_id: str,
        agent_id: str,
        capability: str,
        *,
        approve: bool,
        actor: str = "operator",
    ) -> dict:
        rec = self._require(tenant_id, agent_id)
        detected = {c["name"] for c in rec["analysis"]["capabilities"]}
        if capability not in detected:
            raise ImportError_(f"capability '{capability}' was not detected for this agent")
        approved = set(rec.get("approved_capabilities", []))
        denied = set(rec.get("denied_capabilities", []))
        if approve:
            approved.add(capability)
            denied.discard(capability)
        else:
            denied.add(capability)
            approved.discard(capability)
        rec["approved_capabilities"] = sorted(approved)
        rec["denied_capabilities"] = sorted(denied)
        self.registry.save_dict(rec)
        OnboardingAudit(self._ledger).emit(
            "capability_approved" if approve else "capability_denied",
            tenant_id=tenant_id,
            agent_id=agent_id,
            actor=actor,
            capability=capability,
        )
        return rec

    def approve(
        self,
        tenant_id: str,
        agent_id: str,
        *,
        enabled_skills=None,
        approved_capabilities=None,
        actor: str = "operator",
    ) -> dict:
        rec = self._require(tenant_id, agent_id)
        if enabled_skills is not None:
            valid = {s["skill_id"] for s in rec["analysis"]["skills"]}
            rec["enabled_skills"] = sorted(set(enabled_skills) & valid)
        if approved_capabilities is not None:
            detected = {c["name"] for c in rec["analysis"]["capabilities"]}
            rec["approved_capabilities"] = sorted(set(approved_capabilities) & detected)
            rec["denied_capabilities"] = sorted(detected - set(rec["approved_capabilities"]))
        rec["status"] = str(ImportStatus.APPROVED)
        self.registry.save_dict(rec)
        # generate the EXTERNAL Fortress config (into the runtime dir, not source)
        txn = _txn_from_rec(rec)
        write_config(txn)
        audit = OnboardingAudit(self._ledger)
        audit.emit("admin_reviewed", tenant_id=tenant_id, agent_id=agent_id, actor=actor)
        audit.emit(
            "agent_approved",
            tenant_id=tenant_id,
            agent_id=agent_id,
            actor=actor,
            enabled_skills=len(rec["enabled_skills"]),
            approved_capabilities=len(rec["approved_capabilities"]),
        )
        audit.emit("policy_changed", tenant_id=tenant_id, agent_id=agent_id, actor=actor)
        return rec

    def reject(
        self, tenant_id: str, agent_id: str, *, reason: str = "", actor: str = "operator"
    ) -> dict:
        rec = self._require(tenant_id, agent_id)
        rec["status"] = str(ImportStatus.REJECTED)
        rec["error_message"] = reason
        self.registry.save_dict(rec)
        OnboardingAudit(self._ledger).emit(
            "agent_rejected", tenant_id=tenant_id, agent_id=agent_id, actor=actor, reason=reason
        )
        return rec

    # ------------------------------------------------------------------ #
    # validation (conformance + sandbox hook)
    # ------------------------------------------------------------------ #
    def validate(
        self, tenant_id: str, agent_id: str, *, actor: str = "operator", sandbox=None
    ) -> dict:
        rec = self._require(tenant_id, agent_id)
        audit = OnboardingAudit(self._ledger)
        audit.emit("validation_started", tenant_id=tenant_id, agent_id=agent_id, actor=actor)

        # integrity must still hold before any validation
        ok, reasons = self.registry.verify_integrity(tenant_id, agent_id)
        if not ok:
            rec["status"] = str(ImportStatus.FAILED)
            rec["error_message"] = "AGENT_INTEGRITY_MISMATCH: " + "; ".join(reasons)
            self.registry.save_dict(rec)
            audit.emit(
                "integrity_failed", tenant_id=tenant_id, agent_id=agent_id, outcome="blocked"
            )
            return rec

        txn = _txn_from_rec(rec)
        result = (sandbox or self.sandbox).validate(txn)  # per-call choice overrides default
        rec["validation"] = {
            "agent": str(result.agent),
            "reasons": result.reasons,
            "restrictions": result.restrictions,
            "remediation": result.remediation,
            "skills": result.skills,
            "dynamic_performed": result.dynamic_performed,
            "observations": result.observations,
        }
        from harness.onboarding.models import Conformance

        rec["status"] = str(
            ImportStatus.FAILED if result.agent == Conformance.INCOMPATIBLE else ImportStatus.READY
        )
        self.registry.save_dict(rec)
        audit.emit(
            "validation_completed",
            tenant_id=tenant_id,
            agent_id=agent_id,
            outcome=str(result.agent),
        )
        return rec

    # ------------------------------------------------------------------ #
    # delete (end-to-end removal) + per-agent model governance
    # ------------------------------------------------------------------ #
    def delete(self, tenant_id: str, agent_id: str, *, actor: str = "operator") -> dict:
        """Remove an imported agent end to end: the sealed source + record and the
        generated runtime config. Nothing of the agent remains."""
        import shutil

        self._require(tenant_id, agent_id)  # 404 if unknown (id validated inside)
        removed: list[str] = []
        idir = paths.agent_import_dir(tenant_id, agent_id)
        if idir.exists():
            shutil.rmtree(idir)
            removed.append("sealed source + import record")
        rdir = paths.agent_runtime_dir(tenant_id, agent_id)
        if rdir.exists():
            shutil.rmtree(rdir)
            removed.append("generated runtime config")
        OnboardingAudit(self._ledger).emit(
            "agent_deleted", tenant_id=tenant_id, agent_id=agent_id, actor=actor, removed=removed
        )
        return {"ok": True, "agent_id": agent_id, "removed": removed}

    def set_model(self, tenant_id: str, agent_id: str, model_config: dict) -> dict:
        """Persist the operator-chosen model governance for an imported agent."""
        rec = self._require(tenant_id, agent_id)
        rec["model_config"] = model_config
        self.registry.save_dict(rec)
        OnboardingAudit(self._ledger).emit(
            "policy_changed",
            tenant_id=tenant_id,
            agent_id=agent_id,
            backend=model_config.get("backend"),
            model=model_config.get("model"),
        )
        return rec

    # ------------------------------------------------------------------ #
    # integrity check (runtime gate)
    # ------------------------------------------------------------------ #
    def verify_integrity(self, tenant_id: str, agent_id: str) -> dict:
        ok, reasons = self.registry.verify_integrity(tenant_id, agent_id)
        OnboardingAudit(self._ledger).emit(
            "integrity_verified" if ok else "integrity_failed",
            tenant_id=tenant_id,
            agent_id=agent_id,
            outcome="ok" if ok else "mismatch",
        )
        return {
            "ok": ok,
            "result": "AGENT_INTEGRITY_VERIFIED" if ok else "AGENT_INTEGRITY_MISMATCH",
            "reasons": reasons,
        }

    def generated_config(self, tenant_id: str, agent_id: str) -> dict:
        rec = self._require(tenant_id, agent_id)
        return generate_config(_txn_from_rec(rec))

    # ------------------------------------------------------------------ #
    # two-way update safety — capability-drift detection (read-only)
    # ------------------------------------------------------------------ #
    def recheck_agent(self, tenant_id: str, agent_id: str, *, actor: str = "operator") -> dict:
        """Fortress-update safety: re-analyse the agent's SEALED source with the
        CURRENT analyzers and diff against the stored baseline.

        Catches the case where an AgentFortress/analyzer change would widen or narrow
        what is detected for an already-imported agent. Read-only: neither the sealed
        source nor the persisted record is modified. Fail-closed: drift that widens
        governance is reported as requiring re-approval; nothing is auto-applied.
        """
        from harness.onboarding import drift as _drift

        rec = self._require(tenant_id, agent_id)
        original = paths.original_dir(tenant_id, agent_id)
        analysis = self._analyze(original, agent_id)
        candidate = _drift.surface_from_analysis(
            analysis, package_hash=rec.get("integrity", {}).get("agent_package_hash", "")
        )
        report = _drift.diff_surfaces(
            _drift.surface_from_record(rec),
            candidate,
            agent_id=agent_id,
            tenant_id=tenant_id,
            direction="fortress-recheck",
        )
        self._emit_drift(tenant_id, agent_id, report, actor)
        return report.summary()

    def diff_update(
        self,
        tenant_id: str,
        agent_id: str,
        source: str | Path,
        *,
        source_type: SourceType,
        actor: str = "operator",
    ) -> dict:
        """Agent-update safety: analyse a CANDIDATE new version of an already-imported
        agent (in a throwaway quarantine) and diff it against the sealed baseline.

        The candidate is sealed into a temporary directory, analysed statically, then
        discarded — the existing sealed source and record are never touched (immutable).
        Fail-closed: the returned report flags whether the update widens governance and
        therefore requires fresh operator approval before it could be adopted.
        """
        import shutil
        import tempfile

        from harness.onboarding import drift as _drift

        rec = self._require(tenant_id, agent_id)
        staging = Path(tempfile.mkdtemp(prefix=f"af-update-{agent_id}-"))
        try:
            self._quarantine(source, source_type, staging)
            integ = compute_integrity(staging)
            analysis = self._analyze(staging, agent_id, file_hashes=integ.file_hashes)
            candidate = _drift.surface_from_analysis(
                analysis, package_hash=integ.agent_package_hash
            )
            report = _drift.diff_surfaces(
                _drift.surface_from_record(rec),
                candidate,
                agent_id=agent_id,
                tenant_id=tenant_id,
                direction="agent-update",
            )
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        self._emit_drift(tenant_id, agent_id, report, actor)
        return report.summary()

    def _emit_drift(self, tenant_id: str, agent_id: str, report, actor: str) -> None:
        OnboardingAudit(self._ledger).emit(
            "update_drift_detected" if report.has_drift else "update_no_drift",
            tenant_id=tenant_id,
            agent_id=agent_id,
            actor=actor,
            direction=report.direction,
            widens_governance=report.widens_governance,
            requires_reapproval=report.requires_reapproval,
            added_capabilities=len(report.added_capabilities),
            removed_capabilities=len(report.removed_capabilities),
        )

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _analyze(self, original: Path, agent_id: str, *, file_hashes: dict | None = None):
        """Run the static pipeline on a sealed tree (no code execution)."""
        if file_hashes is None:
            file_hashes = compute_integrity(original).file_hashes
        inventory = build_inventory(original, file_hashes)
        ctx = AnalysisContext(original, inventory)
        analysis = run_analyzers(ctx, list(self.analyzers))
        analysis.graph = build_graph(agent_id, analysis)
        analysis.risk = assess(analysis)
        return analysis

    def _quarantine(self, source, source_type: SourceType, dest: Path) -> None:
        src = Path(source)
        if source_type == SourceType.ZIP:
            if not src.is_file():
                raise ImportError_("uploaded archive not found")
            extract_zip(src, dest)
        elif source_type in (
            SourceType.FOLDER,
            SourceType.LOCAL_PATH,
            SourceType.REPO_PATH,
            SourceType.CONTAINER_FOLDER,
        ):
            if not src.is_dir():
                raise ImportError_("source folder not found")
            copy_tree(src, dest)
        elif source_type == SourceType.GIT_URL:
            raise ImportError_(
                "git URL import requires a configured, network-permitted fetcher; "
                "clone locally and import the folder/zip instead"
            )
        else:  # pragma: no cover - defensive
            raise ImportError_(f"unsupported source type: {source_type}")

    def _set_status(self, txn: ImportTransaction, status: ImportStatus) -> None:
        txn.status = status
        txn.status_history.append({"status": str(status)})

    def _require(self, tenant_id: str, agent_id: str) -> dict:
        rec = self.registry.load(tenant_id, agent_id)
        if rec is None:
            raise ImportError_(f"no agent '{agent_id}' for tenant '{tenant_id}'")
        return rec


def _txn_from_rec(rec: dict) -> ImportTransaction:
    """Build a minimal typed transaction from a persisted record for config/validation.

    Only the fields the generators read are reconstructed into light shims — enough
    for deterministic config generation without a fragile full round-trip.
    """
    from types import SimpleNamespace as NS

    a = rec["analysis"]
    analysis = NS(
        runtime=NS(
            primary_language=a["runtime"]["primary_language"],
            entrypoint=a["runtime"]["entrypoint"],
            entrypoint_confidence=a["runtime"]["entrypoint_confidence"],
        ),
        framework=NS(
            framework=a["framework"]["framework"],
            framework_version=a["framework"]["framework_version"],
        ),
        risk=NS(
            recommended_profile=a["risk"]["recommended_profile"],
            level=a["risk"]["level"],
            reasons=a["risk"]["reasons"],
        ),
        capabilities=[NS(name=c["name"]) for c in a["capabilities"]],
        models=[NS(provider=m["provider"], model=m["model"]) for m in a["models"]],
        tools=[
            NS(name=t["name"], kind=t["kind"], capabilities=t["capabilities"]) for t in a["tools"]
        ],
        network=[
            NS(destination=n["destination"], kind=n["kind"], port=n["port"]) for n in a["network"]
        ],
        secrets=[
            NS(variable_name=s["variable_name"], hardcoded_finding=s["hardcoded_finding"])
            for s in a["secrets"]
        ],
        data=[NS(data_class=d["data_class"]) for d in a["data"]],
        processes=[
            NS(operation=p["operation"], privileged=p["privileged"]) for p in a["processes"]
        ],
        skills=[
            NS(
                skill_id=s["skill_id"],
                version=s["version"],
                skill_hash=s["skill_hash"],
                derived_capabilities=s["derived_capabilities"],
            )
            for s in a["skills"]
        ],
    )
    return NS(  # type: ignore[return-value]
        agent_id=rec["agent_id"],
        tenant_id=rec["tenant_id"],
        agent_version=rec.get("agent_version", "0.0.0"),
        integrity=NS(agent_package_hash=rec["integrity"]["agent_package_hash"]),
        enabled_skills=rec.get("enabled_skills", []),
        skill_permissions=rec.get("skill_permissions", {}),
        approved_capabilities=rec.get("approved_capabilities", []),
        denied_capabilities=rec.get("denied_capabilities", []),
        analysis=analysis,
    )
