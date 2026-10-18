"""McpA2aAnalyzer — detect MCP servers/tools/resources and A2A agents/cards.

MCP (``mcp.json`` / ``.mcp.json`` / mcpServers config) and A2A (agent cards,
``a2a`` endpoints) introduce *external* dependencies. They are captured as tools
and network destinations but never trusted automatically — each becomes a
destination the Fortress policy must evaluate (default deny).
"""

from __future__ import annotations

import json
import re

from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult
from harness.onboarding.models import (
    Capability,
    CapabilityState,
    Confidence,
    Evidence,
    NetworkDependency,
    NetworkKind,
    ToolDependency,
)

_A2A_HINT = re.compile(r"(agent[_-]?card|\.well-known/agent|a2a|AgentCard)", re.I)
_URL = re.compile(r"https?://([A-Za-z0-9.\-]+)(?::(\d+))?")


class McpA2aAnalyzer:
    name = "mcp_a2a"
    version = "1.0"

    def supports(self, ctx: AnalysisContext) -> bool:
        return True

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        tools: list[ToolDependency] = []
        network: list[NetworkDependency] = []
        caps: list[Capability] = []

        # --- MCP: config files declaring servers ---------------------------- #
        for rec in ctx.by_name("mcp.json", ".mcp.json"):
            try:
                cfg = json.loads(ctx.text(rec) or "{}")
            except json.JSONDecodeError:
                continue
            servers = cfg.get("mcpServers") or cfg.get("servers") or {}
            for sname, sconf in (servers.items() if isinstance(servers, dict) else []):
                ev = Evidence(file=rec.relative_path, symbol=sname)
                tools.append(
                    ToolDependency(
                        name=f"mcp:{sname}",
                        kind="mcp",
                        capabilities=["mcp.tool.invoke"],
                        confidence=Confidence.HIGH,
                        evidence=[ev],
                    )
                )
                caps.append(
                    Capability(
                        name="mcp.tool.invoke",
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.HIGH,
                        source_tool=f"mcp:{sname}",
                        evidence=[ev],
                    )
                )
                url = (sconf.get("url") if isinstance(sconf, dict) else "") or ""
                for m in _URL.finditer(url):
                    network.append(
                        NetworkDependency(
                            destination=m.group(1),
                            kind=NetworkKind.MCP_SERVER,
                            port=int(m.group(2)) if m.group(2) else None,
                            confidence=Confidence.HIGH,
                            evidence=[ev],
                        )
                    )

        # --- MCP/A2A: code hints -------------------------------------------- #
        for rec, text in ctx.iter_code_text():
            low = text.lower()
            if "modelcontextprotocol" in low or "from mcp" in low or "import mcp" in low:
                caps.append(
                    Capability(
                        name="mcp.tool.invoke",
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.MEDIUM,
                        source_tool="mcp",
                        evidence=[Evidence(file=rec.relative_path, symbol="mcp")],
                    )
                )
            if _A2A_HINT.search(text):
                caps.append(
                    Capability(
                        name="external_agent.invoke",
                        state=CapabilityState.DETECTED,
                        confidence=Confidence.MEDIUM,
                        source_tool="a2a",
                        evidence=[Evidence(file=rec.relative_path, symbol="a2a")],
                    )
                )
                tools.append(
                    ToolDependency(
                        name="a2a",
                        kind="a2a",
                        capabilities=["external_agent.invoke"],
                        confidence=Confidence.MEDIUM,
                        evidence=[Evidence(file=rec.relative_path, symbol="agent-card")],
                    )
                )

        return AnalyzerResult(tools=tools, network=network, capabilities=caps)
