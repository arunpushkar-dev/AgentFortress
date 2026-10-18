"""DependencyAnalyzer — enumerate declared dependencies across ecosystems.

Parses the common manifests (Python/Node/Go/Rust/Java) into a flat, normalized
``ecosystem:name`` list. This feeds framework/model detection and the conformance
check (can required dependencies resolve?). It reads manifests only — it never
installs or executes anything.
"""

from __future__ import annotations

import json
import re

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult

_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)")
_GO_REQUIRE = re.compile(r"^\s*([\w./\-]+)\s+v[\w.\-]+", re.M)
_CARGO_DEP = re.compile(r"^\s*([A-Za-z0-9_\-]+)\s*=", re.M)
_POM_DEP = re.compile(r"<artifactId>([^<]+)</artifactId>")


class DependencyAnalyzer:
    name = "dependencies"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.by_indicator("dependency_indicator"))

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        deps: list[str] = []
        warnings: list[str] = []
        for rec in ctx.by_indicator("dependency_indicator"):
            name = rec.relative_path.split("/")[-1].lower()
            text = ctx.text(rec)
            try:
                deps.extend(self._parse(name, text))
            except (
                Exception
            ) as exc:  # noqa: BLE001 — a malformed manifest is a warning, not a crash
                warnings.append(f"could not parse {rec.relative_path}: {exc}")
        return AnalyzerResult(dependencies=sorted(set(deps)), warnings=warnings)

    def _parse(self, name: str, text: str) -> list[str]:
        if name in ("requirements.txt", "pipfile"):
            return [
                f"pypi:{_REQ_LINE.match(ln).group(1).lower()}"
                for ln in text.splitlines()
                if ln.strip() and not ln.strip().startswith("#") and _REQ_LINE.match(ln)
            ]
        if name == "pyproject.toml":
            return [
                f"pypi:{m.lower()}"
                for m in re.findall(r'["\']([A-Za-z0-9_.\-]+)[><=~!\s"\']', text)
            ][:200]
        if name in ("package.json",):
            pj = json.loads(text or "{}")
            out = []
            for sect in ("dependencies", "devDependencies"):
                out += [f"npm:{k.lower()}" for k in (pj.get(sect) or {})]
            return out
        if name == "go.mod":
            return [f"go:{m.lower()}" for m in _GO_REQUIRE.findall(text)]
        if name == "cargo.toml":
            return [f"crates:{m.lower()}" for m in _CARGO_DEP.findall(text)]
        if name == "pom.xml":
            return [f"maven:{m.lower()}" for m in _POM_DEP.findall(text)]
        if name in ("build.gradle", "build.gradle.kts"):
            return [f"maven:{m.lower()}" for m in re.findall(r"['\"]([\w.\-]+:[\w.\-]+):", text)]
        return []
