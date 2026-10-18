"""ToolCapabilityAnalyzer — normalize tools/external actions into capabilities.

Scans source for capability signatures (email, shell, database, payment, browser,
http, crm, cloud, queue, filesystem) and emits both a :class:`ToolDependency`
(the integration) and one or more normalized :class:`Capability` entries. Every
capability is ``DETECTED`` — never authorized — and carries file/symbol evidence
and the tool that enables it.
"""

from __future__ import annotations

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import CAPABILITY_SIGNATURES
from harness.onboarding.models import (
    Capability,
    CapabilityState,
    Confidence,
    Evidence,
    ToolDependency,
)


class ToolCapabilityAnalyzer:
    name = "tools"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        caps: dict[tuple[str, str], Capability] = {}
        tools: dict[tuple[str, str], ToolDependency] = {}

        for rec, text in ctx.iter_code_text():
            for pattern, capability, kind in CAPABILITY_SIGNATURES:
                m = pattern.search(text)
                if not m:
                    continue
                ev = Evidence(file=rec.relative_path, symbol=m.group(0)[:60])
                ckey = (capability, "")
                if ckey not in caps:
                    caps[ckey] = Capability(
                        name=capability,
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.MEDIUM,
                        source_tool=kind,
                        evidence=[ev],
                    )
                tkey = (kind, kind)
                t = tools.setdefault(
                    tkey,
                    ToolDependency(
                        name=kind, kind=kind, confidence=Confidence.MEDIUM, evidence=[ev]
                    ),
                )
                if capability not in t.capabilities:
                    t.capabilities.append(capability)

        return AnalyzerResult(capabilities=list(caps.values()), tools=list(tools.values()))
