"""FrameworkAnalyzer — detect the agent framework, if any.

Framework detection is *optional*: unknown/custom agents are fully supported and
simply report ``custom``. Signals come from dependency manifests (strong) and
import statements (medium); the highest-confidence match wins.
"""

from __future__ import annotations

import re

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import FRAMEWORKS
from harness.onboarding.models import Confidence, Evidence, Framework

_IMPORT = re.compile(r"^(?:\s*(?:import|from)\s+|.*require\(['\"]|.*from\s+['\"])([\w.\-/]+)", re.M)
_VERSION = re.compile(r"(?:==|>=|~=|@|:)\s*v?(\d+\.\d+(?:\.\d+)?)")


class FrameworkAnalyzer:
    name = "framework"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        found: dict[str, Framework] = {}

        # Strong: dependency manifests naming the framework package.
        for rec in ctx.by_indicator("dependency_indicator"):
            text = ctx.text(rec)
            low = text.lower()
            for token, label in FRAMEWORKS.items():
                if token in low:
                    ver = ""
                    m = re.search(re.escape(token) + r"[\"']?\s*" + _VERSION.pattern, low)
                    if m:
                        ver = m.group(1)
                    self._offer(
                        found,
                        Framework(
                            framework=label,
                            framework_version=ver,
                            detection_method="dependency",
                            confidence=Confidence.HIGH,
                            evidence=[Evidence(file=rec.relative_path, symbol=token)],
                        ),
                    )

        # Medium: import statements in source.
        for rec, text in ctx.iter_code_text():
            for m in _IMPORT.finditer(text):
                mod = m.group(1).split(".")[0].replace("/", ".").lower()
                full = m.group(1).lower()
                for token, label in FRAMEWORKS.items():
                    if mod == token or full.startswith(token):
                        self._offer(
                            found,
                            Framework(
                                framework=label,
                                detection_method="import",
                                confidence=Confidence.MEDIUM,
                                evidence=[Evidence(file=rec.relative_path, symbol=m.group(1))],
                            ),
                        )

        return AnalyzerResult(frameworks=list(found.values()))

    @staticmethod
    def _offer(found: dict, fw: Framework) -> None:
        rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
        cur = found.get(fw.framework)
        if cur is None or rank[str(fw.confidence)] > rank[str(cur.confidence)]:
            found[fw.framework] = fw
