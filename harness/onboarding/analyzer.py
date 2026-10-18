"""The analyzer plugin contract + the shared context and result merge.

Every analyzer implements one small interface so new languages, frameworks and
skill formats are added without touching the pipeline:

    class AgentAnalyzer:
        name: str
        version: str
        def supports(ctx) -> bool: ...
        def analyze(ctx) -> AnalyzerResult: ...

Analyzers are **static and read-only**: they read the sealed tree through the
shared :class:`AnalysisContext` (which caches bounded text reads) and never write,
execute, or mutate anything. A failing analyzer is isolated — its error is
recorded and the rest still run (fail-open for *analysis*, which only produces
findings; authorization remains deny-by-default elsewhere).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from harness.onboarding import inventory as inv
from harness.onboarding.models import (
    AnalysisResult,
    Capability,
    ConflictFinding,
    DataClassification,
    FileRecord,
    FilesystemFinding,
    Framework,
    ModelDependency,
    NetworkDependency,
    ProcessFinding,
    RuntimeInfo,
    SecretReference,
    SecurityFinding,
    Skill,
    SubAgent,
    ToolDependency,
)


class AnalysisContext:
    """Read-only view of the sealed package shared by every analyzer."""

    def __init__(self, root: Path, files: list[FileRecord]) -> None:
        self.root = root
        self.files = files
        self._text_cache: dict[str, str] = {}

    # --- file selection ---------------------------------------------------- #
    def by_language(self, *languages: str) -> list[FileRecord]:
        want = set(languages)
        return [f for f in self.files if f.language in want]

    def by_indicator(self, indicator: str) -> list[FileRecord]:
        return [f for f in self.files if getattr(f, indicator, False)]

    def by_name(self, *names: str) -> list[FileRecord]:
        want = {n.lower() for n in names}
        return [f for f in self.files if Path(f.relative_path).name.lower() in want]

    def has_language(self, language: str) -> bool:
        return any(f.language == language for f in self.files)

    # --- bounded text access (cached) -------------------------------------- #
    def text(self, rec: FileRecord) -> str:
        if rec.relative_path not in self._text_cache:
            self._text_cache[rec.relative_path] = inv.read_text(self.root / rec.relative_path)
        return self._text_cache[rec.relative_path]

    def iter_code_text(self):
        """Yield (FileRecord, text) for every source file (skips binaries/empties)."""
        for rec in self.files:
            if rec.language and rec.language != "text":
                t = self.text(rec)
                if t:
                    yield rec, t


@dataclass
class AnalyzerResult:
    """One analyzer's contribution; the merger folds these into an AnalysisResult."""

    capabilities: list[Capability] = field(default_factory=list)
    models: list[ModelDependency] = field(default_factory=list)
    tools: list[ToolDependency] = field(default_factory=list)
    network: list[NetworkDependency] = field(default_factory=list)
    secrets: list[SecretReference] = field(default_factory=list)
    data: list[DataClassification] = field(default_factory=list)
    filesystem: list[FilesystemFinding] = field(default_factory=list)
    processes: list[ProcessFinding] = field(default_factory=list)
    skills: list[Skill] = field(default_factory=list)
    subagents: list[SubAgent] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    security_findings: list[SecurityFinding] = field(default_factory=list)
    conflicts: list[ConflictFinding] = field(default_factory=list)
    frameworks: list[Framework] = field(default_factory=list)
    runtime: RuntimeInfo | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@runtime_checkable
class AgentAnalyzer(Protocol):
    name: str
    version: str

    def supports(self, ctx: AnalysisContext) -> bool: ...

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult: ...


_CONF_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}


def _best_confidence(a, b) -> bool:
    """True if a is strictly more confident than b (by rank)."""
    return _CONF_RANK[str(a)] > _CONF_RANK[str(b)]


def run_analyzers(ctx: AnalysisContext, analyzers: list[AgentAnalyzer]) -> AnalysisResult:
    """Run each supporting analyzer in isolation and merge the findings.

    Dedupe is applied to the simple keyed collections; runtime/framework take the
    highest-confidence candidate. A broken analyzer records an error and is
    skipped — analysis never crashes on one bad plugin.
    """
    result = AnalysisResult()
    frameworks: list[Framework] = []
    for analyzer in analyzers:
        try:
            if not analyzer.supports(ctx):
                continue
            part = analyzer.analyze(ctx)
        except Exception as exc:  # noqa: BLE001 — one plugin must not sink the run
            result.errors.append(f"{getattr(analyzer, 'name', analyzer)} failed: {exc}")
            continue
        result.analyzers_run.append(analyzer.name)
        result.capabilities.extend(part.capabilities)
        result.models.extend(part.models)
        result.tools.extend(part.tools)
        result.network.extend(part.network)
        result.secrets.extend(part.secrets)
        result.data.extend(part.data)
        result.filesystem.extend(part.filesystem)
        result.processes.extend(part.processes)
        result.skills.extend(part.skills)
        result.subagents.extend(part.subagents)
        result.dependencies.extend(part.dependencies)
        result.security_findings.extend(part.security_findings)
        result.conflicts.extend(part.conflicts)
        result.warnings.extend(part.warnings)
        result.errors.extend(part.errors)
        frameworks.extend(part.frameworks)
        if part.runtime and (
            result.runtime.primary_language == ""
            or _best_confidence(
                part.runtime.entrypoint_confidence, result.runtime.entrypoint_confidence
            )
        ):
            result.runtime = part.runtime

    _dedupe(result)
    if frameworks:
        frameworks.sort(key=lambda f: _CONF_RANK[str(f.confidence)], reverse=True)
        result.framework = frameworks[0]
    return result


def _dedupe(result: AnalysisResult) -> None:
    result.capabilities = _uniq(
        result.capabilities, key=lambda c: (c.name, c.source_skill, c.source_tool)
    )
    result.models = _uniq(result.models, key=lambda m: (m.provider, m.model))
    result.tools = _uniq(result.tools, key=lambda t: (t.name, t.kind))
    result.network = _uniq(result.network, key=lambda n: (n.destination, n.port))
    result.secrets = _uniq(result.secrets, key=lambda s: s.variable_name)
    result.data = _uniq(result.data, key=lambda d: (str(d.data_class), d.source))
    result.filesystem = _uniq(result.filesystem, key=lambda f: (f.path, str(f.access)))
    result.processes = _uniq(result.processes, key=lambda p: p.operation)
    result.skills = _uniq(result.skills, key=lambda s: s.skill_id)
    result.subagents = _uniq(result.subagents, key=lambda s: s.subagent_id)
    result.dependencies = sorted(set(result.dependencies))


def _uniq(items, key):
    seen = {}
    for it in items:
        k = key(it)
        if k not in seen:
            seen[k] = it
    return list(seen.values())
