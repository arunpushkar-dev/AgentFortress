"""Capability Graph Builder — a normalized, traceable graph of the whole agent.

Nodes: agent, skills, models, tools, data, network, secrets, filesystem,
sub-agents, capabilities. Edges carry a relation (uses/requires/reads/enables/
delegates). Skill→skill edges are supported and circular references are handled
safely (edges are a set; traversal is not required to build it). The graph answers
"where was this detected, which skill uses it, which tool enables it" for every
capability.
"""

from __future__ import annotations

from harness.onboarding.models import (
    AnalysisResult,
    CapabilityGraph,
    GraphEdge,
    GraphNode,
)


def build_graph(agent_id: str, analysis: AnalysisResult) -> CapabilityGraph:
    g = CapabilityGraph()
    seen: set[str] = set()
    edges: set[tuple[str, str, str]] = set()

    def node(nid: str, ntype: str, label: str = "", **attrs) -> str:
        if nid not in seen:
            g.nodes.append(GraphNode(id=nid, kind=ntype, label=label or nid, attrs=attrs))
            seen.add(nid)
        return nid

    def edge(src: str, dst: str, rel: str) -> None:
        key = (src, dst, rel)
        if key not in edges and src != dst:  # drop self-loops; dedupe
            edges.add(key)
            g.edges.append(GraphEdge(src=src, dst=dst, relation=rel))

    root = node(f"agent:{agent_id}", "agent", agent_id)

    for m in analysis.models:
        n = node(
            f"model:{m.provider}:{m.model}".rstrip(":"),
            "model",
            m.model or m.provider,
            provider=m.provider,
            confidence=str(m.confidence),
        )
        edge(root, n, "uses")
    for t in analysis.tools:
        n = node(f"tool:{t.name}", "tool", t.name, kind=t.kind)
        edge(root, n, "uses")
        for cap in t.capabilities:
            c = node(f"cap:{cap}", "capability", cap)
            edge(n, c, "enables")
    for c in analysis.capabilities:
        cn = node(
            f"cap:{c.name}", "capability", c.name, state=str(c.state), confidence=str(c.confidence)
        )
        edge(root, cn, "can")
    for d in analysis.data:
        n = node(f"data:{d.data_class}", "data", str(d.data_class), confidence=str(d.confidence))
        edge(root, n, "reads")
    for net in analysis.network:
        n = node(f"net:{net.destination}", "network", net.destination, kind=str(net.kind))
        edge(root, n, "requires")
    for s in analysis.secrets:
        n = node(f"secret:{s.variable_name}", "secret", s.variable_name, usage=s.usage_type)
        edge(root, n, "requires")
    for f in analysis.filesystem:
        n = node(
            f"fs:{f.path}:{f.access}",
            "filesystem",
            f.path,
            access=str(f.access),
            sensitive=f.sensitive,
        )
        edge(root, n, "accesses")

    # Skills and their fan-out (skill → model/tool/data/secret/network/subagent/skill)
    for sk in analysis.skills:
        sn = node(
            f"skill:{sk.skill_id}",
            "skill",
            sk.skill_name,
            state=str(sk.state),
            risk=str(sk.risk_level),
        )
        edge(root, sn, "has_skill")
        for cap in sk.derived_capabilities:
            edge(sn, node(f"cap:{cap}", "capability", cap), "uses")
        for ref in sk.referenced_models:
            edge(sn, node(f"model:{ref}", "model", ref), "uses")
        for ref in sk.referenced_tools:
            edge(sn, node(f"tool:{ref}", "tool", ref), "uses")
        for ref in sk.referenced_data:
            edge(sn, node(f"data:{ref}", "data", ref), "reads")
        for ref in sk.required_secrets:
            edge(sn, node(f"secret:{ref}", "secret", ref), "requires")
        for ref in sk.required_network_access:
            edge(sn, node(f"net:{ref}", "network", ref), "requires")
        for ref in sk.referenced_subagents:
            edge(sn, node(f"subagent:{ref}", "subagent", ref), "delegates")
        for ref in sk.referenced_skills:  # skill → skill (may be circular; safe)
            edge(sn, node(f"skill:{ref}", "skill", ref), "uses")

    for sa in analysis.subagents:
        an = node(f"subagent:{sa.subagent_id}", "subagent", sa.name, framework=sa.framework)
        edge(root, an, "delegates")
        for ref in sa.models:
            edge(an, node(f"model:{ref}", "model", ref), "uses")
        for ref in sa.tools:
            edge(an, node(f"tool:{ref}", "tool", ref), "uses")
        for ref in sa.skills:
            edge(an, node(f"skill:{ref}", "skill", ref), "has_skill")

    return g
