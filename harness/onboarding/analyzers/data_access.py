"""DataAccessAnalyzer — infer likely data classifications the agent touches.

Keyword/identifier based (PII, CUSTOMER_DATA, FINANCIAL, AUTHENTICATION, HEALTH,
CONFIDENTIAL). Deliberately conservative on confidence — weak evidence is
reported as LOW, never asserted as fact.
"""

from __future__ import annotations

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import DATA_HINTS
from harness.onboarding.models import Confidence, DataClass, DataClassification, Evidence


class DataAccessAnalyzer:
    name = "data_access"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        out: dict[str, DataClassification] = {}
        for rec, text in ctx.iter_code_text():
            for pattern, label in DATA_HINTS:
                m = pattern.search(text)
                if not m:
                    continue
                dc = out.get(label)
                ev = Evidence(file=rec.relative_path, symbol=m.group(0)[:40])
                if dc is None:
                    out[label] = DataClassification(
                        data_class=DataClass(label),
                        source=rec.relative_path,
                        usage="referenced",
                        confidence=Confidence.LOW,
                        evidence=[ev],
                    )
                elif len(dc.evidence) < 5:
                    dc.evidence.append(ev)
                    dc.confidence = Confidence.MEDIUM  # corroborated across files
        return AnalyzerResult(data=list(out.values()))
