"""Capability-drift detection — two-way update safety for imported agents.

Implements the **two-way update safety** half of the Platform & Framework
Independence invariant (PROTOCOL §16a):

- **Agent-update safety.** When an imported agent is updated, the new version is
  re-analysed and *diffed against the sealed baseline* so a change cannot silently
  broaden (or quietly remove) what the agent can do. New capabilities are never
  auto-carried — they surface as drift and stay denied until an operator re-approves.
- **Fortress-update safety.** When AgentFortress itself changes (new/updated
  analyzers), an already-imported agent can be *re-analysed from its sealed source*
  and diffed against the stored baseline, so a detection change that would widen or
  narrow governance is caught, not absorbed silently.

Everything here is **deterministic and fully offline** — it only compares analysis
results (the governance-relevant surface of an agent). It never executes imported
code and never modifies the sealed ``original/`` tree or the persisted record; the
controller methods that use it are read-only and fail-closed (drift that widens
governance is reported as requiring fresh operator approval).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from harness.onboarding.models import AnalysisResult


@dataclass
class GovernanceSurface:
    """The governance-relevant projection of an analysis.

    Only the things that determine what an agent may do / reach — not cosmetic
    details — so a diff reflects a real change in the agent's authority surface.
    """

    framework: str = "custom"
    risk_level: str = ""
    package_hash: str = ""
    capabilities: frozenset[str] = field(default_factory=frozenset)
    tools: frozenset[str] = field(default_factory=frozenset)
    network: frozenset[str] = field(default_factory=frozenset)  # destinations
    models: frozenset[str] = field(default_factory=frozenset)  # "provider:model"
    skills: dict[str, str] = field(default_factory=dict)  # skill_id -> skill_hash


def surface_from_analysis(analysis: AnalysisResult, package_hash: str = "") -> GovernanceSurface:
    """Build a surface from a live :class:`AnalysisResult` (a candidate version)."""
    return GovernanceSurface(
        framework=analysis.framework.framework,
        risk_level=str(analysis.risk.level),
        package_hash=package_hash,
        capabilities=frozenset(c.name for c in analysis.capabilities),
        tools=frozenset(t.name for t in analysis.tools),
        network=frozenset(n.destination for n in analysis.network),
        models=frozenset(f"{m.provider}:{m.model}" for m in analysis.models),
        skills={s.skill_id: s.skill_hash for s in analysis.skills},
    )


def surface_from_record(rec: dict) -> GovernanceSurface:
    """Build a surface from a persisted import record (the sealed baseline)."""
    a = rec.get("analysis", {}) or {}
    integ = rec.get("integrity", {}) or {}
    return GovernanceSurface(
        framework=(a.get("framework", {}) or {}).get("framework", "custom"),
        risk_level=str((a.get("risk", {}) or {}).get("level", "")),
        package_hash=integ.get("agent_package_hash", ""),
        capabilities=frozenset(c["name"] for c in a.get("capabilities", [])),
        tools=frozenset(t["name"] for t in a.get("tools", [])),
        network=frozenset(n["destination"] for n in a.get("network", [])),
        models=frozenset(f"{m['provider']}:{m.get('model', '')}" for m in a.get("models", [])),
        skills={s["skill_id"]: s.get("skill_hash", "") for s in a.get("skills", [])},
    )


@dataclass
class DriftReport:
    """The diff between a baseline surface and a candidate surface.

    ``widens_governance`` is the safety-critical flag: True when the candidate could
    do or reach something the baseline could not (a new capability, tool, network
    destination, skill, or a changed skill). Such drift must never be applied
    silently — ``requires_reapproval`` mirrors it.
    """

    agent_id: str = ""
    tenant_id: str = ""
    direction: str = ""  # "agent-update" | "fortress-recheck"
    baseline_hash: str = ""
    candidate_hash: str = ""
    framework_change: tuple[str, str] | None = None
    risk_change: tuple[str, str] | None = None
    added_capabilities: list[str] = field(default_factory=list)
    removed_capabilities: list[str] = field(default_factory=list)
    added_tools: list[str] = field(default_factory=list)
    removed_tools: list[str] = field(default_factory=list)
    added_network: list[str] = field(default_factory=list)
    removed_network: list[str] = field(default_factory=list)
    added_models: list[str] = field(default_factory=list)
    removed_models: list[str] = field(default_factory=list)
    added_skills: list[str] = field(default_factory=list)
    removed_skills: list[str] = field(default_factory=list)
    changed_skills: list[str] = field(default_factory=list)  # same id, different hash

    @property
    def package_hash_changed(self) -> bool:
        return bool(self.baseline_hash) and self.baseline_hash != self.candidate_hash

    @property
    def widens_governance(self) -> bool:
        """The candidate can do/reach something the baseline could not."""
        return bool(
            self.added_capabilities
            or self.added_tools
            or self.added_network
            or self.added_skills
            or self.changed_skills
        )

    @property
    def requires_reapproval(self) -> bool:
        """Deny-by-default for drift: any widening needs a fresh operator decision."""
        return self.widens_governance

    @property
    def has_drift(self) -> bool:
        return bool(
            self.framework_change
            or self.risk_change
            or self.added_capabilities
            or self.removed_capabilities
            or self.added_tools
            or self.removed_tools
            or self.added_network
            or self.removed_network
            or self.added_models
            or self.removed_models
            or self.added_skills
            or self.removed_skills
            or self.changed_skills
        )

    def summary(self) -> dict:
        return {
            "agent_id": self.agent_id,
            "tenant_id": self.tenant_id,
            "direction": self.direction,
            "has_drift": self.has_drift,
            "widens_governance": self.widens_governance,
            "requires_reapproval": self.requires_reapproval,
            "package_hash_changed": self.package_hash_changed,
            "baseline_hash": self.baseline_hash[:12],
            "candidate_hash": self.candidate_hash[:12],
            "framework_change": list(self.framework_change) if self.framework_change else None,
            "risk_change": list(self.risk_change) if self.risk_change else None,
            "added_capabilities": self.added_capabilities,
            "removed_capabilities": self.removed_capabilities,
            "added_tools": self.added_tools,
            "removed_tools": self.removed_tools,
            "added_network": self.added_network,
            "removed_network": self.removed_network,
            "added_models": self.added_models,
            "removed_models": self.removed_models,
            "added_skills": self.added_skills,
            "removed_skills": self.removed_skills,
            "changed_skills": self.changed_skills,
        }


def diff_surfaces(
    baseline: GovernanceSurface,
    candidate: GovernanceSurface,
    *,
    agent_id: str = "",
    tenant_id: str = "",
    direction: str = "",
) -> DriftReport:
    """Diff two governance surfaces into a :class:`DriftReport` (deterministic)."""
    changed_skills = sorted(
        sid
        for sid, h in candidate.skills.items()
        if sid in baseline.skills and baseline.skills[sid] != h
    )
    return DriftReport(
        agent_id=agent_id,
        tenant_id=tenant_id,
        direction=direction,
        baseline_hash=baseline.package_hash,
        candidate_hash=candidate.package_hash,
        framework_change=(
            (baseline.framework, candidate.framework)
            if baseline.framework != candidate.framework
            else None
        ),
        risk_change=(
            (baseline.risk_level, candidate.risk_level)
            if baseline.risk_level != candidate.risk_level
            else None
        ),
        added_capabilities=sorted(candidate.capabilities - baseline.capabilities),
        removed_capabilities=sorted(baseline.capabilities - candidate.capabilities),
        added_tools=sorted(candidate.tools - baseline.tools),
        removed_tools=sorted(baseline.tools - candidate.tools),
        added_network=sorted(candidate.network - baseline.network),
        removed_network=sorted(baseline.network - candidate.network),
        added_models=sorted(candidate.models - baseline.models),
        removed_models=sorted(baseline.models - candidate.models),
        added_skills=sorted(set(candidate.skills) - set(baseline.skills)),
        removed_skills=sorted(set(baseline.skills) - set(candidate.skills)),
        changed_skills=changed_skills,
    )
