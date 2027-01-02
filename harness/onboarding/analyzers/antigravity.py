"""AntigravityAnalyzer — understand the Google Antigravity agent layout.

Google Antigravity agents converge on the same open standards the rest of the
ecosystem is settling on, plus a Google-specific managed-agent manifest:

  * ``AGENTS.md`` — operating instructions (the cross-tool AGENTS.md standard).
  * ``.agents/skills/<skill>/SKILL.md`` — agent **skills** (the open Skill standard),
    the distinctive Antigravity on-disk layout (skills mounted under ``.agents/skills/``).
  * a **managed-agent manifest** (JSON) — ``type: "antigravity"`` / ``base_agent``
    (e.g. ``antigravity`` / ``antigravity-preview``), an ``agent_config`` block
    (model, max tokens), an ``environment`` block whose ``network`` is an allowlist
    object or the string ``"disabled"``, and an ``allowed_tools`` array.
  * ``rules`` (persistent instructions), ``hooks`` and MCP server configuration
    (the generic McpA2aAnalyzer owns ``mcp.json``; this analyzer stays Antigravity-specific).

Detection only — nothing is authorized and no Antigravity file is modified. This is
a drop-in analyzer (added to ``analyzers/__init__.py::default_analyzers()``); adding a
platform never requires changes to ``harness/`` internals (PROTOCOL §16a —
Platform & Framework Independence).

Refs: antigravity.google/docs; ai.google.dev/gemini-api/docs (Antigravity / managed
agents); the AGENTS.md standard; the Agent Skills / SKILL.md convention.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.models import (
    Capability,
    CapabilityState,
    Confidence,
    Evidence,
    Framework,
    ModelDependency,
    NetworkDependency,
    NetworkKind,
    RuntimeInfo,
    SecurityFinding,
    Skill,
    SkillCategory,
    SkillState,
    ToolDependency,
)

_HOST = re.compile(r"https?://([A-Za-z0-9.\-]+)(?::(\d+))?")
# Keys that mark a JSON blob as an Antigravity managed-agent manifest.
_MANIFEST_MARKERS = ("agent_config", "base_agent", "allowed_tools")


def _under(rel: str, *segments: str) -> bool:
    parts = [p.lower() for p in Path(rel).parts]
    return all(seg in parts for seg in segments)


def _infer_provider(model: str, base_agent: str) -> str:
    m = (model or "").lower()
    if "antigravity" in (base_agent or "").lower() or m.startswith("gemini"):
        return "google"
    if m.startswith(("gpt-", "o1", "o3", "o4")):
        return "openai"
    if m.startswith("claude"):
        return "anthropic"
    return "google"  # Antigravity default stack


def _is_antigravity_manifest(obj: object) -> bool:
    return isinstance(obj, dict) and (
        str(obj.get("type") or "").lower() == "antigravity"
        or "antigravity" in str(obj.get("base_agent") or "").lower()
        or any(k in obj for k in _MANIFEST_MARKERS)
    )


class AntigravityAnalyzer:
    name = "antigravity"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        # Distinctive on-disk layout: skills mounted under .agents/ (esp .agents/skills/).
        if any(_under(f.relative_path, ".agents") for f in ctx.files):
            return True
        # Or a managed-agent manifest declaring the antigravity agent type/base.
        for rec in ctx.files:
            if rec.relative_path.lower().endswith(".json"):
                try:
                    if _is_antigravity_manifest(json.loads(ctx.text(rec))):
                        return True
                except (ValueError, TypeError):
                    continue
        return False

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        res = AnalyzerResult()
        evidence_files: list[str] = []
        has_layout = any(_under(f.relative_path, ".agents") for f in ctx.files)

        # --- .agents/skills/<skill>/SKILL.md → skills ----------------------- #
        for rec in ctx.files:
            if (
                _under(rec.relative_path, ".agents", "skills")
                and Path(rec.relative_path).name.upper() == "SKILL.MD"
            ):
                folder = Path(rec.relative_path).parent.name.lower() or "skill"
                text = ctx.text(rec)
                res.skills.append(
                    Skill(
                        skill_id=f"antigravity-skill-{folder}",
                        skill_name=folder,
                        skill_type="antigravity_skill",
                        description=_first_line(text),
                        source_path=rec.relative_path,
                        categories=[SkillCategory.WORKFLOW],
                        state=SkillState.DISCOVERED,
                        confidence=Confidence.HIGH,
                        evidence=[
                            Evidence(file=rec.relative_path, detail="antigravity skill (SKILL.md)")
                        ],
                    )
                )
                evidence_files.append(rec.relative_path)

        # --- AGENTS.md (instructions) --------------------------------------- #
        for rec in ctx.by_name("agents.md"):
            evidence_files.append(rec.relative_path)

        # --- managed-agent manifest(s) -------------------------------------- #
        for rec in ctx.files:
            if not rec.relative_path.lower().endswith(".json"):
                continue
            try:
                obj = json.loads(ctx.text(rec))
            except (ValueError, TypeError):
                continue
            if not _is_antigravity_manifest(obj):
                continue
            evidence_files.append(rec.relative_path)
            self._manifest(res, rec.relative_path, obj)

        conf = Confidence.HIGH if has_layout or evidence_files else Confidence.MEDIUM
        res.frameworks.append(
            Framework(
                framework="antigravity",
                detection_method="antigravity_layout" if has_layout else "antigravity_manifest",
                confidence=conf,
                evidence=[Evidence(file=f) for f in evidence_files[:3]]
                or [Evidence(detail="Antigravity manifest present")],
            )
        )
        # The orchestrator is the Antigravity runtime; claim it only as a fallback
        # (the merge keeps a higher-confidence code entrypoint if one exists).
        res.runtime = RuntimeInfo(
            languages=["antigravity"],
            primary_language="antigravity",
            entrypoint="antigravity",
            entrypoint_detection_method="antigravity",
            entrypoint_confidence=Confidence.MEDIUM,
            evidence=[Evidence(detail="Google Antigravity project (.agents / manifest)")],
        )
        return res

    def _manifest(self, res: AnalyzerResult, file_ref: str, obj: dict) -> None:
        cfg = obj.get("agent_config") if isinstance(obj.get("agent_config"), dict) else {}
        base_agent = str(obj.get("base_agent") or "")
        model = str(cfg.get("model") or obj.get("model") or base_agent or "")
        if model:
            res.models.append(
                ModelDependency(
                    provider=_infer_provider(model, base_agent),
                    model=model,
                    source="antigravity_manifest",
                    confidence=Confidence.HIGH,
                    evidence=[Evidence(file=file_ref, symbol=f"model={model}")],
                )
            )

        # allowed_tools -> tool + capability
        allowed = obj.get("allowed_tools")
        if isinstance(allowed, list):
            for t in allowed:
                tname = str(t)
                ev = Evidence(file=file_ref, symbol=f"allowed_tools[{tname}]")
                res.tools.append(
                    ToolDependency(
                        name=f"antigravity:{tname}",
                        kind="antigravity_tool",
                        capabilities=["tool.invoke"],
                        confidence=Confidence.HIGH,
                        evidence=[ev],
                    )
                )
                res.capabilities.append(
                    Capability(
                        name="tool.invoke",
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.HIGH,
                        source_tool=f"antigravity:{tname}",
                        evidence=[ev],
                    )
                )
            if "*" in {str(t) for t in allowed}:
                res.security_findings.append(
                    SecurityFinding(
                        code="ANTIGRAVITY_WILDCARD_TOOLS",
                        severity="medium",
                        message="allowed_tools grants '*' (all tools). Fortress tool allow-list "
                        "(ASI02, least agency) remains authoritative regardless.",
                        file_reference=file_ref,
                        remediation="Grant only the tools the agent needs in its fortress profile. (Not auto-fixed.)",
                    )
                )

        # environment.network: "disabled" (good) | {allowlist:[...]} | absent
        env = obj.get("environment") if isinstance(obj.get("environment"), dict) else {}
        net = env.get("network", "__absent__")
        if isinstance(net, dict):
            for host in net.get("allowlist") or []:
                for m in _HOST.finditer(str(host)) or []:
                    res.network.append(
                        NetworkDependency(
                            destination=m.group(1),
                            kind=NetworkKind.EXTERNAL_API,
                            port=int(m.group(2)) if m.group(2) else None,
                            confidence=Confidence.HIGH,
                            evidence=[
                                Evidence(file=file_ref, symbol="environment.network.allowlist")
                            ],
                        )
                    )
                if "://" not in str(host):  # bare host in allowlist
                    res.network.append(
                        NetworkDependency(
                            destination=str(host),
                            kind=NetworkKind.EXTERNAL_API,
                            confidence=Confidence.HIGH,
                            evidence=[
                                Evidence(file=file_ref, symbol="environment.network.allowlist")
                            ],
                        )
                    )
        elif net == "__absent__":
            res.security_findings.append(
                SecurityFinding(
                    code="ANTIGRAVITY_NO_EGRESS_POLICY",
                    severity="medium",
                    message="managed-agent manifest declares no environment.network policy. "
                    "Fortress network-egress guardrail (LLM02, default-deny) remains authoritative.",
                    file_reference=file_ref,
                    remediation="Declare an egress allowlist (or 'disabled'); the fortress enforces "
                    "egress regardless of this field. (Not auto-fixed.)",
                )
            )


def _first_line(text: str) -> str:
    for line in text.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            return s[:120]
    return ""
