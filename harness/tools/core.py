"""Core tools available to every fortress (subject to per-FTE grants + guardrails).

These register into the GLOBAL_REGISTRY. File tools are confined to the FTE's
scoped workspace (path-escape attempts are refused). ``bash`` is a Phase-2
placeholder - real shell execution only ever happens inside the Docker sandbox
(Phase 5). ``http_get``/``dns_lookup`` touch the network; their destinations are
governed in CODE by the network-egress guardrail (LLM02) at the gate, before the
call runs (default-deny; see ``guardrails/checks/network_check.py``).
"""

from __future__ import annotations

from pathlib import Path

from harness.tools.base import ToolContext, ToolError, ToolResult
from harness.tools.registry import tool


def _resolve(ctx: ToolContext, path: str) -> Path:
    """Resolve ``path`` inside the workspace, refusing any escape (ASI05 defence)."""
    base = ctx.workspace.resolve()
    target = (base / path).resolve()
    if base != target and base not in target.parents:
        raise ToolError(f"path '{path}' escapes the workspace")
    return target


@tool
def read(ctx: ToolContext, path: str) -> ToolResult:
    """Read a UTF-8 text file from the workspace."""
    target = _resolve(ctx, path)
    if not target.exists():
        raise ToolError(f"file not found: {path}")
    if not target.is_file():
        raise ToolError(f"not a file: {path}")
    return ToolResult.success(target.read_text(encoding="utf-8"))


@tool
def write(ctx: ToolContext, path: str, content: str) -> ToolResult:
    """Write text to a file in the workspace (creating parent dirs)."""
    target = _resolve(ctx, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return ToolResult.success(f"wrote {len(content)} chars to {path}", path=str(target))


@tool(name="list")
def list_dir(ctx: ToolContext, path: str = ".") -> ToolResult:
    """List the entries of a directory in the workspace."""
    target = _resolve(ctx, path)
    if not target.exists():
        raise ToolError(f"directory not found: {path}")
    if not target.is_dir():
        raise ToolError(f"not a directory: {path}")
    entries = sorted(p.name + ("/" if p.is_dir() else "") for p in target.iterdir())
    return ToolResult.success("\n".join(entries) if entries else "(empty)")


@tool
def bash(ctx: ToolContext, command: str) -> ToolResult:
    """Run a shell command inside the session's disposable sandbox."""
    sandbox = ctx.extras.get("sandbox")
    if sandbox is None:
        # No sandbox attached -> refuse. Shell commands NEVER run in the control
        # plane; a sandbox must be explicitly bound to the session (ASI05).
        return ToolResult.failure("no sandbox is attached to this session; shell execution refused")
    result = sandbox.exec(command)
    if result.blocked:
        return ToolResult.failure(f"blocked by execution guardrail: {result.reason}")
    body = f"exit={result.exit_code}\n{result.stdout}".rstrip()
    if result.stderr:
        body += f"\n[stderr]\n{result.stderr.rstrip()}"
    return ToolResult.success(body) if result.exit_code == 0 else ToolResult.failure(body)


@tool
def http_get(ctx: ToolContext, url: str, timeout: int = 15) -> ToolResult:
    """HTTP GET a URL and return status + a truncated body (network; egress-gated at the guardrail gate)."""
    import urllib.error
    import urllib.request

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AgentFortress/0"})
        with urllib.request.urlopen(
            req, timeout=timeout
        ) as resp:  # noqa: S310 - governed by egress guardrails
            body = resp.read(20000).decode("utf-8", errors="replace")
            return ToolResult.success(f"HTTP {resp.status}\n{body}", status=resp.status)
    except urllib.error.URLError as exc:
        raise ToolError(f"request failed: {exc}") from exc


@tool
def dns_lookup(ctx: ToolContext, hostname: str) -> ToolResult:
    """Resolve a hostname to its IP addresses (passive recon)."""
    import socket

    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ToolError(f"DNS lookup failed for '{hostname}': {exc}") from exc
    addrs = sorted({info[4][0] for info in infos})
    return ToolResult.success("\n".join(addrs), addresses=addrs)
