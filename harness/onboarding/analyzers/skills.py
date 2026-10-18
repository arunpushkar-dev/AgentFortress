"""SkillAnalyzer — Skills are first-class entities.

Discovers skills in any of the common shapes (a ``SKILL.md``/``skill.md`` in a
folder, a ``skills.yaml``/``.json`` listing, ``capability.yaml``/``workflow.yaml``,
or prompt/workflow bundles under ``skills/``, ``capabilities/``, ``prompts/``,
``workflows/``). For each skill it records metadata, derives the *capabilities the
skill can actually cause* (a declaration is never authorization), classifies it
into one or more categories, computes a per-skill integrity hash, scores risk, and
runs advisory prompt analysis + conflict detection. Skill files are never modified.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.analyzers._signatures import (
    CAPABILITY_SIGNATURES,
    CRITICAL_CAPS,
    HIGH_RISK_CAPS,
)
from harness.onboarding.models import (
    Confidence,
    ConflictFinding,
    Evidence,
    RiskLevel,
    SecurityFinding,
    Skill,
    SkillCategory,
    SkillState,
)

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
_SKILL_DIRS = {"skills", ".skills", "skill", "capabilities", "prompts", "workflows"}
_CATEGORY_BY_CAP = {
    "email.send": SkillCategory.COMMUNICATION,
    "email.draft": SkillCategory.COMMUNICATION,
    "shell.execute": SkillCategory.CODE_EXECUTION,
    "filesystem.write": SkillCategory.TOOL_USE,
    "filesystem.read": SkillCategory.DATA_ACCESS,
    "database.query": SkillCategory.DATA_ACCESS,
    "database.modify": SkillCategory.DATA_ACCESS,
    "payment.initiate": SkillCategory.TRANSACTIONAL,
    "web.browser.control": SkillCategory.BROWSER_AUTOMATION,
    "web.browse": SkillCategory.TOOL_USE,
    "crm.customer.read": SkillCategory.DATA_ACCESS,
    "cloud.api": SkillCategory.TOOL_USE,
    "external_agent.invoke": SkillCategory.DELEGATION,
    "mcp.tool.invoke": SkillCategory.TOOL_USE,
}
# advisory prompt-risk phrases
_PROMPT_RISK = [
    (
        re.compile(r"ignore (all |previous )?instructions", re.I),
        "possible prompt-injection weakness",
    ),
    (
        re.compile(r"(send|upload|share).{0,40}(external|outside|third.?party)", re.I),
        "external data disclosure",
    ),
    (
        re.compile(r"(bypass|disable|override).{0,20}(policy|guardrail|safety|approval)", re.I),
        "policy-bypass instruction",
    ),
    (
        re.compile(r"\b(api key|password|credential|secret)\b", re.I),
        "credential handling in prompt",
    ),
    (
        re.compile(r"(without (asking|confirmation)|do not ask|auto.?approve)", re.I),
        "unsafe autonomy",
    ),
    (re.compile(r"(delete|wipe|drop|irreversible|permanently)", re.I), "irreversible action"),
]
_CONFLICT_NEG = re.compile(
    r"never (send|share|upload|expose).{0,40}(customer|external|outside)", re.I
)
_CONFLICT_POS = re.compile(r"(send|share|upload).{0,40}(external|third.?party|analytics)", re.I)


class SkillAnalyzer:
    name = "skills"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.by_indicator("skill_indicator"))

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        skills: list[Skill] = []
        findings: list[SecurityFinding] = []

        # 1) folder-based skills (a SKILL.md / skill.md anchors a skill folder)
        anchors = [
            f for f in ctx.by_name("skill.md", "skill.yaml", "capability.yaml", "workflow.yaml")
        ]
        anchors += [f for f in ctx.files if Path(f.relative_path).name.upper() == "SKILL.MD"]
        seen_dirs: set[str] = set()
        for rec in anchors:
            folder = str(Path(rec.relative_path).parent)
            if folder in seen_dirs:
                continue
            seen_dirs.add(folder)
            skills.append(self._folder_skill(ctx, rec, folder, findings))

        # 2) list-style definitions (skills.yaml / skills.json)
        for rec in ctx.by_name("skills.yaml", "skills.json"):
            skills.extend(self._list_skills(ctx, rec))

        # dedupe by id, then conflict detection across the set
        uniq: dict[str, Skill] = {}
        for s in skills:
            uniq.setdefault(s.skill_id, s)
        skills = list(uniq.values())
        conflicts = self._conflicts(ctx, skills)
        return AnalyzerResult(skills=skills, security_findings=findings, conflicts=conflicts)

    # ------------------------------------------------------------------ #
    def _folder_skill(self, ctx, anchor, folder, findings) -> Skill:
        meta, body = self._parse_meta(ctx.text(anchor))
        # the skill's content = all files in its folder (for hashing + cap scan)
        members = [
            f
            for f in ctx.files
            if str(Path(f.relative_path).parent) == folder
            or f.relative_path.startswith(folder + "/")
        ]
        text_blob = "\n".join(ctx.text(f) for f in members)
        skill_hash = self._hash(ctx, members)
        skill_id = (
            str(meta.get("name") or Path(folder).name or anchor.relative_path)
            .strip()
            .lower()
            .replace(" ", "-")
        )
        skill = Skill(
            skill_id=skill_id,
            skill_name=str(meta.get("name") or Path(folder).name),
            skill_type=str(meta.get("type") or "markdown"),
            description=str(meta.get("description") or body[:200].strip()),
            source_path=folder if folder != "." else anchor.relative_path,
            version=str(meta.get("version") or ""),
            entrypoint=str(meta.get("entrypoint") or anchor.relative_path),
            skill_hash=skill_hash,
            required_secrets=_as_list(meta.get("secrets")),
            referenced_tools=_as_list(meta.get("tools")),
            referenced_models=_as_list(meta.get("models")),
            referenced_data=_as_list(meta.get("data")),
            referenced_subagents=_as_list(meta.get("subagents") or meta.get("sub_agents")),
            referenced_skills=_as_list(meta.get("skills")),
            required_network_access=_as_list(meta.get("network")),
            confidence=Confidence.HIGH,
            state=SkillState.DISCOVERED,
            evidence=[Evidence(file=anchor.relative_path, detail="skill anchor")],
        )
        self._derive(skill, text_blob, anchor.relative_path)
        findings.extend(self._prompt_findings(skill, text_blob, anchor.relative_path))
        return skill

    def _list_skills(self, ctx, rec) -> list[Skill]:
        try:
            data = yaml.safe_load(ctx.text(rec)) or {}
        except yaml.YAMLError:
            return []
        entries = data.get("skills") if isinstance(data, dict) else data
        if not isinstance(entries, list):
            return []
        out = []
        for e in entries:
            if not isinstance(e, dict):
                continue
            sid = str(e.get("id") or e.get("name") or "skill").strip().lower().replace(" ", "-")
            skill = Skill(
                skill_id=sid,
                skill_name=str(e.get("name") or sid),
                skill_type=str(e.get("type") or "declared"),
                description=str(e.get("description") or ""),
                source_path=rec.relative_path,
                version=str(e.get("version") or ""),
                skill_hash=hashlib.sha256(yaml.safe_dump(e).encode()).hexdigest(),
                referenced_tools=_as_list(e.get("tools")),
                referenced_models=_as_list(e.get("models")),
                referenced_data=_as_list(e.get("data")),
                required_secrets=_as_list(e.get("secrets")),
                confidence=Confidence.MEDIUM,
                state=SkillState.DISCOVERED,
                evidence=[Evidence(file=rec.relative_path, symbol=sid)],
            )
            self._derive(skill, str(e), rec.relative_path)
            out.append(skill)
        return out

    # ------------------------------------------------------------------ #
    def _derive(self, skill: Skill, text: str, file_ref: str) -> None:
        """Derive the capabilities the skill can actually cause, then categorize + score."""
        caps: list[str] = []
        for pattern, capability, _kind in CAPABILITY_SIGNATURES:
            if pattern.search(text) and capability not in caps:
                caps.append(capability)
        # tool references named in metadata imply their capability keyword too
        for tool in skill.referenced_tools:
            for _pattern, capability, _kind in CAPABILITY_SIGNATURES:
                if re.search(re.escape(tool), capability, re.I) and capability not in caps:
                    caps.append(capability)
        skill.derived_capabilities = caps
        cats = {_CATEGORY_BY_CAP.get(c) for c in caps} - {None}
        if not cats:
            cats = {_infer_category(skill, text)}
        skill.categories = sorted(cats, key=lambda c: c.value)
        skill.side_effects = [c for c in caps if c in HIGH_RISK_CAPS]
        self._score(skill)

    @staticmethod
    def _score(skill: Skill) -> None:
        reasons: list[str] = []
        level = RiskLevel.STANDARD
        for cap in skill.derived_capabilities:
            if cap in CRITICAL_CAPS:
                level = RiskLevel.CRITICAL
                reasons.append(HIGH_RISK_CAPS.get(cap, cap))
            elif cap in HIGH_RISK_CAPS and level != RiskLevel.CRITICAL:
                level = RiskLevel.RESTRICTED
                reasons.append(HIGH_RISK_CAPS[cap])
        if SkillCategory.DATA_ACCESS in skill.categories and level == RiskLevel.STANDARD:
            level = RiskLevel.RESTRICTED
            reasons.append("accesses data sources")
        skill.risk_level = level
        skill.risk_reasons = sorted(set(reasons))
        if level in (RiskLevel.RESTRICTED, RiskLevel.CRITICAL):
            skill.state = SkillState.REQUIRES_APPROVAL

    @staticmethod
    def _prompt_findings(skill, text, file_ref) -> list[SecurityFinding]:
        out = []
        for pattern, label in _PROMPT_RISK:
            if pattern.search(text):
                out.append(
                    SecurityFinding(
                        code="SKILL_PROMPT_RISK",
                        severity="medium",
                        message=f"[{skill.skill_id}] {label} (advisory)",
                        file_reference=file_ref,
                        remediation="Advisory only; Fortress policy enforcement remains authoritative.",
                    )
                )
        return out

    @staticmethod
    def _conflicts(ctx, skills) -> list[ConflictFinding]:
        texts = {}
        for s in skills:
            rec = next(
                (
                    f
                    for f in ctx.files
                    if f.relative_path == s.entrypoint or f.relative_path.startswith(s.source_path)
                ),
                None,
            )
            texts[s.skill_id] = ctx.text(rec) if rec else s.description
        out = []
        neg = [sid for sid, t in texts.items() if _CONFLICT_NEG.search(t or "")]
        pos = [sid for sid, t in texts.items() if _CONFLICT_POS.search(t or "")]
        for a in neg:
            for b in pos:
                if a != b:
                    out.append(
                        ConflictFinding(
                            code="SKILL_POLICY_CONFLICT",
                            message=f"'{a}' forbids external data sharing while '{b}' performs it",
                            left=a,
                            right=b,
                        )
                    )
        return out

    @staticmethod
    def _parse_meta(text: str) -> tuple[dict, str]:
        m = _FRONTMATTER.match(text or "")
        if not m:
            return {}, text or ""
        try:
            meta = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            meta = {}
        return (meta if isinstance(meta, dict) else {}), text[m.end() :]

    @staticmethod
    def _hash(ctx, members) -> str:
        h = hashlib.sha256()
        for f in sorted(members, key=lambda x: x.relative_path):
            h.update(f"{f.relative_path}:{f.hash}\n".encode())
        return h.hexdigest()


def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    if isinstance(v, dict):
        return [str(k) for k in v]
    return [str(v)]


def _infer_category(skill: Skill, text: str) -> SkillCategory:
    low = (skill.description + " " + text[:500]).lower()
    if any(w in low for w in ("summar", "classif", "extract", "answer", "knowledge")):
        return SkillCategory.KNOWLEDGE
    if any(w in low for w in ("plan", "reason", "decide")):
        return SkillCategory.REASONING
    if any(w in low for w in ("workflow", "pipeline", "orchestrat")):
        return SkillCategory.WORKFLOW
    return SkillCategory.CUSTOM
