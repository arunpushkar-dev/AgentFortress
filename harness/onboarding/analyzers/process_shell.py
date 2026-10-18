"""ProcessShellAnalyzer — detect process spawning, shell exec and privileged needs.

Flags ``subprocess`` / ``os.system`` / ``child_process`` / ``Runtime.exec`` /
``exec.Command``, Docker-socket access and privileged markers. These are reported
and left to policy (ALLOW / DENY / RESTRICT / REQUIRE APPROVAL / MARK
INCOMPATIBLE) — the calls themselves are never rewritten.
"""

from __future__ import annotations

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import PROCESS_SIGNATURES
from harness.onboarding.models import (
    Confidence,
    Evidence,
    ProcessFinding,
    SecurityFinding,
)


class ProcessShellAnalyzer:
    name = "process_shell"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        out: dict[str, ProcessFinding] = {}
        findings: list[SecurityFinding] = []

        for rec, text in ctx.iter_code_text():
            for pattern, op, privileged in PROCESS_SIGNATURES:
                m = pattern.search(text)
                if not m:
                    continue
                if op not in out:
                    out[op] = ProcessFinding(
                        operation=op,
                        privileged=privileged,
                        confidence=Confidence.MEDIUM,
                        evidence=[Evidence(file=rec.relative_path, symbol=m.group(0)[:40])],
                    )
                if privileged:
                    findings.append(
                        SecurityFinding(
                            code=(
                                "PRIVILEGED_OPERATION"
                                if op != "docker_socket"
                                else "DOCKER_SOCKET_ACCESS"
                            ),
                            severity="high",
                            message=f"privileged/host operation detected: {op}",
                            file_reference=rec.relative_path,
                            remediation="Fortress runs the agent without host privileges; if the agent truly "
                            "requires this it may be INCOMPATIBLE. (Not auto-fixed.)",
                        )
                    )
        return AnalyzerResult(processes=list(out.values()), security_findings=findings)
