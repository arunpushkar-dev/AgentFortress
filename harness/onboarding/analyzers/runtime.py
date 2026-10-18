"""RuntimeAnalyzer — detect languages and the likely entrypoint.

Entrypoint detection is multi-signal (Dockerfile CMD/ENTRYPOINT, package.json
scripts, pyproject scripts, conventional filenames, README) and reports a
confidence. It never silently guesses: with no strong signal the confidence is
LOW and the entrypoint is left for the administrator to confirm.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.models import Confidence, Evidence, RuntimeInfo

_CONVENTIONAL = [
    "app.py",
    "main.py",
    "server.py",
    "run.py",
    "__main__.py",
    "index.js",
    "server.js",
    "index.ts",
    "src/index.ts",
    "src/main.ts",
    "main.go",
    "src/main.rs",
    "Main.java",
]
_DOCKER_CMD = re.compile(r"^\s*(?:CMD|ENTRYPOINT)\s+(.+)$", re.I | re.M)
_PY_SCRIPT = re.compile(r"([\w./-]+\.py)")


class RuntimeAnalyzer:
    name = "runtime"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        counts: Counter[str] = Counter()
        for rec in ctx.files:
            if rec.language and rec.language not in (
                "markdown",
                "text",
                "yaml",
                "json",
                "toml",
                "config",
            ):
                counts[rec.language] += 1
        languages = [lang for lang, _ in counts.most_common()]
        primary = languages[0] if languages else ""

        entry, method, conf, ev = self._entrypoint(ctx, primary)
        info = RuntimeInfo(
            languages=languages,
            primary_language=primary,
            entrypoint=entry,
            entrypoint_detection_method=method,
            entrypoint_confidence=conf,
            evidence=ev,
        )
        warnings = []
        if entry and conf == Confidence.LOW:
            warnings.append("entrypoint is a low-confidence guess; confirm before running")
        if not entry:
            warnings.append("unable to determine startup command with confidence")
        return AnalyzerResult(runtime=info, warnings=warnings)

    def _entrypoint(self, ctx, primary):
        # 1) Dockerfile CMD/ENTRYPOINT — strong signal.
        for rec in ctx.by_name("dockerfile"):
            m = _DOCKER_CMD.search(ctx.text(rec))
            if m:
                return (
                    m.group(1).strip(),
                    "dockerfile",
                    Confidence.HIGH,
                    [Evidence(file=rec.relative_path, symbol="CMD/ENTRYPOINT")],
                )
        # 2) package.json "scripts.start" / "main".
        for rec in ctx.by_name("package.json"):
            try:
                pj = json.loads(ctx.text(rec) or "{}")
            except json.JSONDecodeError:
                pj = {}
            start = (pj.get("scripts") or {}).get("start") or pj.get("main")
            if start:
                return (
                    str(start),
                    "package.json",
                    Confidence.HIGH,
                    [Evidence(file=rec.relative_path, symbol="scripts.start/main")],
                )
        # 3) pyproject [project.scripts].
        for rec in ctx.by_name("pyproject.toml"):
            text = ctx.text(rec)
            if "[project.scripts]" in text or "console_scripts" in text:
                m = _PY_SCRIPT.search(text)
                if m:
                    return (
                        m.group(1),
                        "pyproject.scripts",
                        Confidence.MEDIUM,
                        [Evidence(file=rec.relative_path, symbol="project.scripts")],
                    )
        # 4) conventional filename present at an expected location.
        present = {f.relative_path for f in ctx.files}
        for cand in _CONVENTIONAL:
            if cand in present or Path(cand).name in {Path(p).name for p in present}:
                match = (
                    cand
                    if cand in present
                    else next(p for p in present if Path(p).name == Path(cand).name)
                )
                return (
                    match,
                    "conventional_filename",
                    Confidence.MEDIUM,
                    [Evidence(file=match, detail="conventional entrypoint name")],
                )
        # 5) README startup hint.
        for rec in ctx.by_name("readme.md", "readme"):
            m = re.search(r"(?:python|node|uvicorn|go run|java -jar)\s+([\w./-]+)", ctx.text(rec))
            if m:
                return (
                    m.group(0),
                    "readme",
                    Confidence.LOW,
                    [Evidence(file=rec.relative_path, detail="startup hint in docs")],
                )
        return ("", "none", Confidence.LOW, [])
