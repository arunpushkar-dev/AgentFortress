"""Component 2: Tools - @tool registry, auto-schema, core tools (Phase 2)."""

from __future__ import annotations

from harness.tools import a2a_tools as _a2a_tools  # noqa: E402,F401

# Importing core registers the core tools into GLOBAL_REGISTRY as a side effect.
from harness.tools import core as _core  # noqa: E402,F401
from harness.tools import memory_tools as _memory_tools  # noqa: E402,F401
from harness.tools.base import ToolContext, ToolError, ToolResult
from harness.tools.registry import (
    GLOBAL_REGISTRY,
    Tool,
    ToolParam,
    ToolRegistry,
    build_tool,
    tool,
)

__all__ = [
    "ToolContext",
    "ToolError",
    "ToolResult",
    "Tool",
    "ToolParam",
    "ToolRegistry",
    "build_tool",
    "tool",
    "GLOBAL_REGISTRY",
]
