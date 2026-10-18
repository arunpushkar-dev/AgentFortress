"""CodexAnalyzer — understand the OpenAI Codex CLI project layout.

Agents built with Codex carry ``AGENTS.md`` (instructions) and a ``.codex/
config.toml`` declaring the model/provider, the ``approval_policy`` and
``sandbox_mode``, ``[mcp_servers.*]`` servers (TOML, not ``mcp.json``) and named
``[profiles.*]``; custom prompts live in ``.codex/prompts/*.md``.

This analyzer detects the framework, parses the TOML config into model + MCP tool/
network dependencies, surfaces prompts as workflow skills, and flags dangerous
governance settings (``sandbox_mode = "danger-full-access"``, ``approval_policy =
"never"``) as security findings. Detection only — nothing is authorized, and no
Codex file is modified.
"""

from __future__ import annotations

import re
import tomllib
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

# Codex config keys that, if present, strongly indicate a Codex project.
_CODEX_MARKERS = ("approval_policy", "sandbox_mode", "model_provider")
_HOST = re.compile(r"https?://([A-Za-z0-9.\-]+)(?::(\d+))?")


def _is_under(rel: str, *segments: str) -> bool:
    parts = [p.lower() for p in Path(rel).parts]
    return all(seg in parts for seg in segments)


class CodexAnalyzer:
    name = "codex"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        if any(_is_under(f.relative_path, ".codex") for f in ctx.files):
            return True
        if any(Path(f.relative_path).name.upper() == "AGENTS.MD" for f in ctx.files):
            return True
        for rec in ctx.by_name("config.toml"):
            if any(k in ctx.text(rec) for k in _CODEX_MARKERS):
                return True
        return False

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        res = AnalyzerResult()
        evidence_files: list[str] = []
        is_codex_layout = any(_is_under(f.relative_path, ".codex") for f in ctx.files)

        # --- .codex/config.toml (or any config.toml with codex markers) ----- #
        for rec in ctx.by_name("config.toml"):
            text = ctx.text(rec)
            if not (
                _is_under(rec.relative_path, ".codex") or any(k in text for k in _CODEX_MARKERS)
            ):
                continue
            try:
                cfg = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                continue
            evidence_files.append(rec.relative_path)
            self._config(res, rec.relative_path, cfg)

        # --- .codex/prompts/*.md → workflow skills -------------------------- #
        for rec in ctx.files:
            if _is_under(
                rec.relative_path, ".codex", "prompts"
            ) and rec.relative_path.lower().endswith(".md"):
                pid = Path(rec.relative_path).stem.lower()
                res.skills.append(
                    Skill(
                        skill_id=f"prompt-{pid}",
                        skill_name=f"/{pid}",
                        skill_type="codex_prompt",
                        description=ctx.text(rec)[:120].strip(),
                        source_path=rec.relative_path,
                        categories=[SkillCategory.WORKFLOW],
                        state=SkillState.DISCOVERED,
                        confidence=Confidence.HIGH,
                        evidence=[Evidence(file=rec.relative_path, detail="codex custom prompt")],
                    )
                )
                evidence_files.append(rec.relative_path)

        # --- framework + entrypoint ----------------------------------------- #
        conf = Confidence.HIGH if (is_codex_layout or evidence_files) else Confidence.MEDIUM
        res.frameworks.append(
            Framework(
                framework="codex",
                detection_method="codex_layout" if is_codex_layout else "agents_md",
                confidence=conf,
                evidence=[Evidence(file=f) for f in evidence_files[:3]]
                or [Evidence(detail="AGENTS.md present")],
            )
        )
        # The orchestrator is the `codex` CLI; only claim it when there is no code
        # entrypoint (merge keeps a higher-confidence code entrypoint if one exists).
        res.runtime = RuntimeInfo(
            languages=["codex"],
            primary_language="codex",
            entrypoint="codex",
            entrypoint_detection_method="codex",
            entrypoint_confidence=Confidence.MEDIUM,
            evidence=[Evidence(detail="Codex project (AGENTS.md / .codex)")],
        )
        return res

    def _config(self, res: AnalyzerResult, file_ref: str, cfg: dict) -> None:
        # model / provider
        model = str(cfg.get("model") or "")
        provider = str(
            cfg.get("model_provider") or ("openai" if model.startswith(("o", "gpt-")) else "")
        )
        if provider or model:
            res.models.append(
                ModelDependency(
                    provider=provider or "openai",
                    model=model,
                    source="codex_config",
                    confidence=Confidence.HIGH,
                    evidence=[Evidence(file=file_ref, symbol=f"model={model}")],
                )
            )

        # mcp servers (TOML table) -> tools + network
        for sname, sconf in (cfg.get("mcp_servers") or {}).items():
            ev = Evidence(file=file_ref, symbol=f"mcp_servers.{sname}")
            res.tools.append(
                ToolDependency(
                    name=f"mcp:{sname}",
                    kind="mcp",
                    capabilities=["mcp.tool.invoke"],
                    confidence=Confidence.HIGH,
                    evidence=[ev],
                )
            )
            res.capabilities.append(
                Capability(
                    name="mcp.tool.invoke",
                    state=CapabilityState.DETECTED,
                    confidence=Confidence.HIGH,
                    source_tool=f"mcp:{sname}",
                    evidence=[ev],
                )
            )
            url = str((sconf or {}).get("url") or "")
            for m in _HOST.finditer(url):
                res.network.append(
                    NetworkDependency(
                        destination=m.group(1),
                        kind=NetworkKind.MCP_SERVER,
                        port=int(m.group(2)) if m.group(2) else None,
                        confidence=Confidence.HIGH,
                        evidence=[ev],
                    )
                )

        # dangerous governance settings (top-level + any profile)
        scopes = [("config", cfg)] + [
            (f"profiles.{pn}", pc) for pn, pc in (cfg.get("profiles") or {}).items()
        ]
        for label, scope in scopes:
            if str(scope.get("sandbox_mode") or "") == "danger-full-access":
                res.security_findings.append(
                    SecurityFinding(
                        code="CODEX_FULL_ACCESS_SANDBOX",
                        severity="high",
                        message=f"[{label}] sandbox_mode = 'danger-full-access' (unrestricted host access)",
                        file_reference=file_ref,
                        remediation="Fortress runs the agent in its own restricted sandbox regardless; "
                        "this setting does not apply inside the fortress. (Not auto-fixed.)",
                    )
                )
            if str(scope.get("approval_policy") or "") == "never":
                res.security_findings.append(
                    SecurityFinding(
                        code="CODEX_NO_APPROVAL",
                        severity="medium",
                        message=f"[{label}] approval_policy = 'never' (no human approval for actions)",
                        file_reference=file_ref,
                        remediation="Fortress approval/HITL policy remains authoritative. (Not auto-fixed.)",
                    )
                )
