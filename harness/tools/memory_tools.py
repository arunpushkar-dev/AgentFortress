"""Memory-facing tools: recall, remember, web_search.

These register into the GLOBAL_REGISTRY and operate purely through
``ctx.extras`` (the MemoryManager / web searcher the runtime attaches), so the
tools package stays independent of the memory package.
"""

from __future__ import annotations

from harness.tools.base import ToolContext, ToolResult
from harness.tools.registry import tool


@tool
def recall(ctx: ToolContext, query: str, k: int = 3) -> ToolResult:
    """Retrieve relevant trusted knowledge from long-term memory."""
    mem = ctx.extras.get("memory")
    if mem is None:
        return ToolResult.failure("no memory is attached to this session")
    return ToolResult.success(mem.recall(query, k=k))


@tool
def remember(ctx: ToolContext, note: str, title: str = "", severity: str = "info") -> ToolResult:
    """Persist an important note/finding to long-term memory (harness-owned write)."""
    mem = ctx.extras.get("memory")
    if mem is None:
        return ToolResult.failure("no memory is attached to this session")
    finding = mem.remember(note, author=ctx.extras.get("role", ""), title=title, severity=severity)
    return ToolResult.success(f"remembered finding: {finding.title} (severity={finding.severity})")


@tool
def web_search(ctx: ToolContext, query: str, k: int = 3) -> ToolResult:
    """Search the web via the configured provider (results ingested as UNTRUSTED)."""
    searcher = ctx.extras.get("web_search")
    if searcher is None:
        return ToolResult.failure("no web search provider is configured for this session")
    results = searcher(query) or []
    mem = ctx.extras.get("memory")
    snippets: list[str] = []
    for r in results[:k]:
        text = r if isinstance(r, str) else str(r.get("snippet", r))
        if mem is not None:
            mem.ingest(text, source="web", trusted=False)  # quarantined by policy
        snippets.append(text)
    return ToolResult.success("\n---\n".join(snippets) if snippets else "(no results)")
