"""The delegate tool: hand a sub-task to a peer FTE (gated by the A2A broker).

Operates via ctx.extras (broker, role, delegation_depth) so the tools package
stays independent of the a2a package. The broker enforces the interaction matrix,
callable flag, and delegation-depth cap before the peer ever runs.
"""

from __future__ import annotations

from harness.tools.base import ToolContext, ToolResult
from harness.tools.registry import tool


@tool
def delegate(ctx: ToolContext, role: str, task: str) -> ToolResult:
    """Delegate a sub-task to a peer FTE by role and return its result."""
    broker = ctx.extras.get("broker")
    if broker is None:
        return ToolResult.failure("no A2A broker is attached to this session")
    caller = ctx.extras.get("role", "")
    depth = int(ctx.extras.get("delegation_depth", 0))
    # Models often structure the task as an object (Goal/Background/Inputs/...);
    # the A2A message is a signed string, so flatten any non-string into readable
    # text rather than failing the delegation.
    if not isinstance(task, str):
        if isinstance(task, dict):
            task = "\n".join(f"{k}: {v}" for k, v in task.items() if str(v).strip())
        elif isinstance(task, (list, tuple)):
            task = "\n".join(str(x) for x in task)
        else:
            task = str(task)
    result = broker.delegate(caller, role, task, depth)
    if not result.ok:
        return ToolResult.failure(f"delegation refused: {result.reason}")
    return ToolResult.success(result.result)
