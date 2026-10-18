"""Conformance + Sandbox validation.

Two layers:

* :func:`static_conformance` — deterministic, offline checks: integrity holds, the
  entrypoint is known, model/tool/skill/network/filesystem requirements are
  externally governable, and no requirement forces source modification. Returns
  COMPATIBLE / COMPATIBLE_WITH_RESTRICTIONS / INCOMPATIBLE with reasons and
  remediation. This is what CI and the offline flow run.

* :class:`SandboxValidator` — the hook where the *original* agent is executed in a
  restricted sandbox (no prod secrets/db/network/host, ephemeral workspace) for
  dynamic discovery. Running arbitrary imported code can't be offline/deterministic,
  so the default ``NullSandboxValidator`` performs **no execution** and says so; a
  real runner (e.g. built on ``harness.environment`` Docker sandbox) plugs in here
  without changing the pipeline. It never generates modified source.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from harness.onboarding.models import AnalysisResult, Conformance, ImportTransaction

# Requirements that cannot be satisfied without changing the agent's source/host →
# INCOMPATIBLE (we never modify source to make them safe).
_INCOMPATIBLE_PROCESSES = {"docker_socket", "privileged"}


@dataclass
class ConformanceResult:
    agent: Conformance = Conformance.COMPATIBLE
    reasons: list[str] = field(default_factory=list)
    restrictions: list[str] = field(default_factory=list)
    remediation: list[str] = field(default_factory=list)
    skills: dict[str, str] = field(default_factory=dict)  # skill_id -> Conformance
    dynamic_performed: bool = False
    observations: dict[str, list[str]] = field(default_factory=dict)


def static_conformance(txn: ImportTransaction) -> ConformanceResult:
    a: AnalysisResult = txn.analysis
    res = ConformanceResult()

    # Hard incompatibilities — would require host changes or source remediation.
    for p in a.processes:
        if p.operation in _INCOMPATIBLE_PROCESSES or p.privileged:
            res.agent = Conformance.INCOMPATIBLE
            res.reasons.append(f"requires privileged/host operation: {p.operation}")
            res.remediation.append(
                "Fortress runs agents without host privileges or Docker socket access. "
                "Remove the host dependency in your agent (we do not modify source)."
            )

    # Entrypoint must be known to run it unchanged.
    if not a.runtime.entrypoint:
        res.agent = _downgrade(res.agent, Conformance.COMPATIBLE_WITH_RESTRICTIONS)
        res.restrictions.append(
            "startup command unconfirmed — administrator must specify the entrypoint"
        )

    # Governable-but-restricted conditions (handled by the environment, not the code).
    if any(c.name == "shell.execute" for c in a.capabilities):
        res.agent = _downgrade(res.agent, Conformance.COMPATIBLE_WITH_RESTRICTIONS)
        res.restrictions.append("shell execution present — governed by policy (default deny)")
    if a.network:
        res.restrictions.append("outbound network governed by egress policy (default deny)")
    if any(m.provider not in ("ollama", "unknown") for m in a.models):
        res.restrictions.append("external model calls governed via egress proxy / endpoint config")
        res.agent = _downgrade(res.agent, Conformance.COMPATIBLE_WITH_RESTRICTIONS)

    # Per-skill conformance (static): loads/parses + integrity present + governable.
    for s in a.skills:
        verdict = Conformance.COMPATIBLE
        if s.skill_hash == "":
            verdict = Conformance.COMPATIBLE_WITH_RESTRICTIONS
        if any(c in ("shell.execute", "payment.initiate") for c in s.derived_capabilities):
            verdict = Conformance.COMPATIBLE_WITH_RESTRICTIONS
        res.skills[s.skill_id] = str(verdict)

    if res.agent == Conformance.COMPATIBLE and res.restrictions:
        res.agent = Conformance.COMPATIBLE_WITH_RESTRICTIONS
    return res


def _downgrade(cur: Conformance, to: Conformance) -> Conformance:
    order = {
        Conformance.COMPATIBLE: 0,
        Conformance.COMPATIBLE_WITH_RESTRICTIONS: 1,
        Conformance.INCOMPATIBLE: 2,
    }
    return to if order[to] > order[cur] else cur


class SandboxValidator(Protocol):
    def validate(self, txn: ImportTransaction) -> ConformanceResult: ...


class NullSandboxValidator:
    """Default: no dynamic execution (keeps the offline flow deterministic).

    Runs static conformance and records that dynamic discovery was not performed.
    A real sandbox runner implements the same interface and sets
    ``dynamic_performed=True`` with observed destinations/skills/etc.
    """

    name = "null_sandbox"

    def validate(self, txn: ImportTransaction) -> ConformanceResult:
        res = static_conformance(txn)
        res.dynamic_performed = False
        res.observations = {"note": ["dynamic sandbox execution not performed in this environment"]}
        return res
