"""Risk Analyzer — deterministic, explainable governance recommendation.

No opaque AI score. Risk is a pure function of concrete, enumerated factors
(sensitive data, external models, internet, shell, file writes, DB modification,
financial actions, email, credentials, privileged ops, browser automation,
external delegation, hardcoded secrets, and the risk of enabled skills/sub-agents).
Each contributing factor yields a human-readable reason, and the recommended
governance profile (STANDARD / RESTRICTED / CRITICAL) is derived from them.
"""

from __future__ import annotations

from harness.onboarding.models import (
    AnalysisResult,
    Confidence,
    GovernanceProfile,
    RiskAssessment,
    RiskLevel,
)

# capability -> (level it forces, reason)
_CAP_RISK: dict[str, tuple[RiskLevel, str]] = {
    "shell.execute": (RiskLevel.CRITICAL, "Agent can execute shell commands"),
    "payment.initiate": (RiskLevel.CRITICAL, "Agent can initiate payments"),
    "database.modify": (RiskLevel.RESTRICTED, "Agent can modify a database"),
    "email.send": (RiskLevel.RESTRICTED, "Agent can send email"),
    "filesystem.write": (RiskLevel.RESTRICTED, "Agent can write to the filesystem"),
    "web.browser.control": (RiskLevel.RESTRICTED, "Agent can drive a web browser"),
    "cloud.api": (RiskLevel.RESTRICTED, "Agent can call cloud control-plane APIs"),
    "external_agent.invoke": (RiskLevel.RESTRICTED, "Agent can delegate to external agents"),
}
_SENSITIVE_DATA = {"PII", "FINANCIAL", "HEALTH", "AUTHENTICATION", "CUSTOMER_DATA", "RESTRICTED"}


def assess(analysis: AnalysisResult) -> RiskAssessment:
    reasons: list[str] = []
    factors: dict[str, object] = {}
    level = RiskLevel.STANDARD

    def bump(to: RiskLevel, reason: str) -> None:
        nonlocal level
        order = {RiskLevel.STANDARD: 0, RiskLevel.RESTRICTED: 1, RiskLevel.CRITICAL: 2}
        if order[to] > order[level]:
            level = to
        if reason not in reasons:
            reasons.append(reason)

    cap_names = {c.name for c in analysis.capabilities}
    for sk in analysis.skills:
        cap_names |= set(sk.derived_capabilities)
    for cap in sorted(cap_names):
        if cap in _CAP_RISK:
            to, reason = _CAP_RISK[cap]
            bump(to, reason)
    factors["capabilities"] = sorted(cap_names)

    sensitive = sorted({str(d.data_class) for d in analysis.data} & _SENSITIVE_DATA)
    if sensitive:
        bump(RiskLevel.RESTRICTED, f"Sensitive data detected: {', '.join(sensitive)}")
    factors["sensitive_data"] = sensitive

    external_models = sorted(
        {m.provider for m in analysis.models if m.provider not in ("ollama", "unknown")}
    )
    if external_models:
        bump(RiskLevel.RESTRICTED, f"External model provider used: {', '.join(external_models)}")
    factors["external_models"] = external_models

    if analysis.network:
        factors["network_destinations"] = [n.destination for n in analysis.network]
        bump(RiskLevel.RESTRICTED, "Agent requires outbound network access")

    if any(p.privileged for p in analysis.processes):
        bump(RiskLevel.CRITICAL, "Agent requires privileged/host operations")
    if any(f.code == "HARDCODED_SECRET" for f in analysis.security_findings):
        bump(RiskLevel.RESTRICTED, "Hardcoded secret detected in source")

    # enabled/at-risk skills contribute their own risk to the agent
    for sk in analysis.skills:
        if sk.risk_level == RiskLevel.CRITICAL:
            bump(RiskLevel.CRITICAL, f"Skill '{sk.skill_id}' is critical-risk")
        elif sk.risk_level == RiskLevel.RESTRICTED:
            bump(RiskLevel.RESTRICTED, f"Skill '{sk.skill_id}' requires restricted governance")
    if analysis.conflicts:
        bump(RiskLevel.RESTRICTED, "Conflicting skill policies detected")

    profile = {
        RiskLevel.STANDARD: GovernanceProfile.STANDARD,
        RiskLevel.RESTRICTED: GovernanceProfile.RESTRICTED,
        RiskLevel.CRITICAL: GovernanceProfile.CRITICAL,
    }[level]
    # confidence: lower it if the agent is mostly low-confidence detections
    conf = Confidence.HIGH if reasons else Confidence.MEDIUM
    return RiskAssessment(
        level=level,
        recommended_profile=profile,
        reasons=reasons or ["No elevated-risk factors detected"],
        factors=factors,
        confidence=conf,
    )
