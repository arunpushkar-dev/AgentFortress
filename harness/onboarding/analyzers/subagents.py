"""SubAgentAnalyzer — detect embedded or referenced sub-agents.

Sub-agents appear as folders under ``agents/`` / ``subagents/`` (each with its own
manifest or system prompt) or as framework constructs (CrewAI ``Agent(...)``,
AutoGen assistants, LangGraph nodes). Captured with their own runtime/model/tool
hints. Sub-agents do NOT inherit the parent's permissions — the model records them
as distinct principals whose effective permissions are decided explicitly.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.models import Confidence, Evidence, SubAgent

_SUBAGENT_DIRS = {"agents", "subagents", "sub_agents", "sub-agents"}
_CONSTRUCT = re.compile(
    r"""(?:Agent|AssistantAgent|ConversableAgent)\(\s*(?:name\s*=\s*)?["']([^"']+)["']"""
)


class SubAgentAnalyzer:
    name = "subagents"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.by_indicator("subagent_indicator")) or True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        out: dict[str, SubAgent] = {}

        # 1) folder-based sub-agents (a manifest/prompt under agents/ or subagents/)
        for rec in ctx.files:
            parts = [p.lower() for p in Path(rec.relative_path).parts]
            if not (set(parts) & _SUBAGENT_DIRS):
                continue
            name = Path(rec.relative_path).parent.name
            fname = Path(rec.relative_path).name.lower()
            if fname in ("agent.yaml", "agent.yml", "config.yaml") or fname.endswith(
                "system_prompt.md"
            ):
                sid = name.lower().replace(" ", "-")
                if sid in out:
                    continue
                meta = {}
                if fname.endswith((".yaml", ".yml")):
                    try:
                        meta = yaml.safe_load(ctx.text(rec)) or {}
                    except yaml.YAMLError:
                        meta = {}
                out[sid] = SubAgent(
                    subagent_id=sid,
                    name=str((meta or {}).get("name", name)),
                    purpose=str(
                        (meta or {}).get("purpose") or (meta or {}).get("description") or ""
                    ),
                    source_path=str(Path(rec.relative_path).parent),
                    framework=str((meta or {}).get("framework", "")),
                    confidence=Confidence.HIGH,
                    evidence=[Evidence(file=rec.relative_path, detail="sub-agent manifest")],
                )

        # 2) framework constructs in source (CrewAI / AutoGen / LangGraph)
        for rec, text in ctx.iter_code_text():
            for m in _CONSTRUCT.finditer(text):
                sid = m.group(1).strip().lower().replace(" ", "-")
                if sid and sid not in out:
                    out[sid] = SubAgent(
                        subagent_id=sid,
                        name=m.group(1),
                        source_path=rec.relative_path,
                        delegation_relationship="child",
                        confidence=Confidence.MEDIUM,
                        evidence=[Evidence(file=rec.relative_path, symbol=m.group(0)[:50])],
                    )

        return AnalyzerResult(subagents=list(out.values()))
