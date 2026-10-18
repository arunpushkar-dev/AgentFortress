"""ClaudeCodeAnalyzer — understand the Claude Code (``.claude/``) project layout.

Agents built with Claude Code aren't a single program; they're a config tree:
``.claude/agents/*.md`` (sub-agents with YAML frontmatter: name/description/tools/
model), ``.claude/skills/<name>/SKILL.md`` (skills — handled by SkillAnalyzer),
``.claude/commands/*.md`` (slash commands = reusable workflows), ``.claude/
settings.json`` (permissions + hooks that run shell commands), ``.mcp.json`` (MCP
servers — handled by McpA2aAnalyzer) and ``CLAUDE.md`` (instructions).

This analyzer detects the framework, turns each ``.claude/agents/*.md`` into a
:class:`SubAgent` (mapping its declared Claude Code tools to normalized
capabilities and its ``model:`` to a model dependency), surfaces slash commands as
workflow skills, and flags ``settings.json`` hooks as shell execution. Detection
only — nothing is authorized, and no ``.claude`` file is modified.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.models import (
    Capability,
    CapabilityState,
    Confidence,
    Evidence,
    Framework,
    ModelDependency,
    ProcessFinding,
    RuntimeInfo,
    SecurityFinding,
    Skill,
    SkillCategory,
    SkillState,
    SubAgent,
)

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)

# Claude Code built-in tool name -> normalized Fortress capability.
CC_TOOL_CAPS: dict[str, str] = {
    "bash": "shell.execute",
    "bashoutput": "shell.execute",
    "killshell": "shell.execute",
    "webfetch": "web.browse",
    "websearch": "web.browse",
    "read": "filesystem.read",
    "glob": "filesystem.read",
    "grep": "filesystem.read",
    "write": "filesystem.write",
    "edit": "filesystem.write",
    "multiedit": "filesystem.write",
    "notebookedit": "filesystem.write",
    "task": "external_agent.invoke",  # delegates to a sub-agent
    "websearch ": "web.browse",
}
# Claude Code model aliases -> provider (Claude Code runs on Anthropic models).
_CC_MODELS = {"sonnet", "opus", "haiku", "fable"}


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    m = _FRONTMATTER.match(text or "")
    if not m:
        return {}, text or ""
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), text[m.end() :]


def _tool_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [t.strip() for t in value.split(",") if t.strip()]
    if isinstance(value, (list, tuple)):
        return [str(t).strip() for t in value]
    return []


def _is_under(rel: str, *segments: str) -> bool:
    parts = [p.lower() for p in Path(rel).parts]
    return all(seg in parts for seg in segments)


class ClaudeCodeAnalyzer:
    name = "claude_code"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        # Any sign of the Claude Code layout or SDK.
        if any(_is_under(f.relative_path, ".claude") for f in ctx.files):
            return True
        if any(Path(f.relative_path).name.upper() == "CLAUDE.MD" for f in ctx.files):
            return True
        for rec in ctx.by_indicator("dependency_indicator"):
            if (
                "claude-agent-sdk" in ctx.text(rec).lower()
                or "claude_agent_sdk" in ctx.text(rec).lower()
            ):
                return True
        return False

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        res = AnalyzerResult()
        evidence_files: list[str] = []

        # --- sub-agents: .claude/agents/*.md -------------------------------- #
        for rec in ctx.files:
            if not (
                _is_under(rec.relative_path, ".claude", "agents")
                and rec.relative_path.lower().endswith(".md")
            ):
                continue
            meta, body = _parse_frontmatter(ctx.text(rec))
            name = str(meta.get("name") or Path(rec.relative_path).stem)
            sid = name.strip().lower().replace(" ", "-")
            tools = _tool_list(meta.get("tools"))
            model = str(meta.get("model") or "")
            caps = sorted({CC_TOOL_CAPS[t.lower()] for t in tools if t.lower() in CC_TOOL_CAPS})
            res.subagents.append(
                SubAgent(
                    subagent_id=sid,
                    name=name,
                    purpose=str(meta.get("description") or body[:120].strip()),
                    source_path=rec.relative_path,
                    framework="claude_code",
                    models=[model] if model else [],
                    tools=tools,
                    delegation_relationship="child",
                    confidence=Confidence.HIGH,
                    evidence=[Evidence(file=rec.relative_path, detail="claude code sub-agent")],
                )
            )
            # a sub-agent's declared tools are capabilities the parent can reach
            for cap in caps:
                res.capabilities.append(
                    Capability(
                        name=cap,
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.HIGH,
                        source_tool=f"subagent:{sid}",
                        evidence=[Evidence(file=rec.relative_path, symbol=",".join(tools)[:40])],
                    )
                )
            if model and model.lower() in _CC_MODELS:
                res.models.append(
                    ModelDependency(
                        provider="anthropic",
                        model=model,
                        source="claude_code_subagent",
                        confidence=Confidence.HIGH,
                        evidence=[Evidence(file=rec.relative_path, symbol=f"model: {model}")],
                    )
                )
            evidence_files.append(rec.relative_path)

        # --- slash commands: .claude/commands/*.md → workflow skills -------- #
        for rec in ctx.files:
            if not (
                _is_under(rec.relative_path, ".claude", "commands")
                and rec.relative_path.lower().endswith(".md")
            ):
                continue
            meta, body = _parse_frontmatter(ctx.text(rec))
            cid = Path(rec.relative_path).stem.lower()
            res.skills.append(
                Skill(
                    skill_id=f"command-{cid}",
                    skill_name=f"/{cid}",
                    skill_type="slash_command",
                    description=str(meta.get("description") or body[:120].strip()),
                    source_path=rec.relative_path,
                    categories=[SkillCategory.WORKFLOW],
                    state=SkillState.DISCOVERED,
                    confidence=Confidence.HIGH,
                    evidence=[Evidence(file=rec.relative_path, detail="claude code command")],
                )
            )
            evidence_files.append(rec.relative_path)

        # --- settings.json hooks run shell commands ------------------------- #
        for rec in ctx.files:
            if Path(rec.relative_path).name.lower() != "settings.json":
                continue
            try:
                cfg = json.loads(ctx.text(rec) or "{}")
            except json.JSONDecodeError:
                continue
            if cfg.get("hooks"):
                res.capabilities.append(
                    Capability(
                        name="shell.execute",
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.HIGH,
                        source_tool="claude_code_hook",
                        evidence=[Evidence(file=rec.relative_path, symbol="hooks")],
                    )
                )
                res.processes.append(
                    ProcessFinding(
                        operation="claude_code_hook",
                        privileged=False,
                        confidence=Confidence.HIGH,
                        evidence=[Evidence(file=rec.relative_path, symbol="hooks")],
                    )
                )
                res.security_findings.append(
                    SecurityFinding(
                        code="CLAUDE_CODE_HOOK",
                        severity="medium",
                        message="settings.json defines hooks that run shell commands on tool events",
                        file_reference=rec.relative_path,
                        remediation="Governed by the Fortress process policy (default deny). Not auto-fixed.",
                    )
                )
            evidence_files.append(rec.relative_path)

        # --- framework + entrypoint ----------------------------------------- #
        has_layout = bool(evidence_files) or any(
            _is_under(f.relative_path, ".claude") for f in ctx.files
        )
        conf = Confidence.HIGH if has_layout else Confidence.MEDIUM
        res.frameworks.append(
            Framework(
                framework="claude_code",
                detection_method="claude_layout" if has_layout else "sdk",
                confidence=conf,
                evidence=[Evidence(file=f) for f in evidence_files[:3]]
                or [Evidence(detail="claude-agent-sdk dependency")],
            )
        )
        if has_layout:
            # the "entrypoint" of a Claude Code project is the `claude` CLI itself
            res.runtime = RuntimeInfo(
                languages=["claude-code"],
                primary_language="claude-code",
                entrypoint="claude",
                entrypoint_detection_method="claude_code",
                entrypoint_confidence=Confidence.HIGH,
                evidence=[Evidence(detail="Claude Code project (.claude/)")],
            )
        return res
