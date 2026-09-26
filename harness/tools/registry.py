"""The @tool registry: auto-generates JSON schemas from function signatures.

A tool author writes a plain, typed, documented Python function; the decorator
derives the machine-readable schema (name, description, parameters) that the loop
advertises to the model and validates calls against. This keeps tools honest and
self-describing - no hand-maintained schemas that drift from the code.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, get_type_hints

from harness.tools.base import ToolContext, ToolError, ToolResult

# Map Python types to JSON-schema primitive types.
_JSON_TYPES: dict[type, str] = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
}


@dataclass
class ToolParam:
    name: str
    type: str
    required: bool
    description: str = ""


@dataclass
class Tool:
    """A registered tool: its callable plus the derived schema."""

    name: str
    description: str
    params: list[ToolParam]
    func: Callable[..., Any]
    wants_context: bool

    def json_schema(self) -> dict[str, Any]:
        """OpenAI-style function schema (also fine for prompt-embedded tool lists)."""
        properties = {
            p.name: {"type": p.type, **({"description": p.description} if p.description else {})}
            for p in self.params
        }
        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": [p.name for p in self.params if p.required],
            },
        }

    def validate_args(self, args: dict[str, Any]) -> None:
        """Per-tool argument validation (required present, no unknowns, basic types)."""
        allowed = {p.name for p in self.params}
        unknown = set(args) - allowed
        if unknown:
            raise ToolError(f"unknown argument(s): {', '.join(sorted(unknown))}")
        for p in self.params:
            if p.required and p.name not in args:
                raise ToolError(f"missing required argument: {p.name}")


def _py_type_to_json(annotation: Any) -> str:
    origin = getattr(annotation, "__origin__", None)
    if origin in _JSON_TYPES:
        return _JSON_TYPES[origin]
    return _JSON_TYPES.get(annotation, "string")


def build_tool(func: Callable[..., Any], *, name: str | None = None) -> Tool:
    """Introspect ``func`` into a :class:`Tool`. A ``ctx: ToolContext`` param is hidden."""
    sig = inspect.signature(func)
    hints = get_type_hints(func)
    doc = inspect.getdoc(func) or ""
    description = doc.strip().splitlines()[0] if doc else (name or func.__name__)

    params: list[ToolParam] = []
    wants_context = False
    for pname, param in sig.parameters.items():
        annotation = hints.get(pname, str)
        # The context parameter is injected by the harness, never by the model.
        if pname == "ctx" or annotation is ToolContext:
            wants_context = True
            continue
        required = param.default is inspect.Parameter.empty
        params.append(ToolParam(name=pname, type=_py_type_to_json(annotation), required=required))

    return Tool(
        name=name or func.__name__,
        description=description,
        params=params,
        func=func,
        wants_context=wants_context,
    )


class ToolRegistry:
    """Holds tools and executes them with validation + uniform error capture."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, func: Callable[..., Any] | None = None, *, name: str | None = None):
        """Use as ``@registry.register`` or ``@registry.register(name="x")``."""

        def _wrap(f: Callable[..., Any]) -> Callable[..., Any]:
            tool = build_tool(f, name=name)
            if tool.name in self._tools:
                raise ValueError(f"tool '{tool.name}' already registered")
            self._tools[tool.name] = tool
            return f

        return _wrap(func) if func is not None else _wrap

    def add(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError:
            raise ToolError(f"no such tool: {name}") from None

    def has(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return sorted(self._tools)

    def schemas(self, only: list[str] | None = None) -> list[dict[str, Any]]:
        selected = (
            self._tools.values()
            if only is None
            else (self._tools[n] for n in only if n in self._tools)
        )
        return [t.json_schema() for t in selected]

    def execute(self, name: str, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Validate + run a tool, capturing any failure as a structured result."""
        try:
            tool = self.get(name)
            tool.validate_args(args)
        except ToolError as exc:
            return ToolResult.failure(str(exc))

        call_args = dict(args)
        if tool.wants_context:
            call_args["ctx"] = ctx
        try:
            out = tool.func(**call_args)
        except ToolError as exc:
            return ToolResult.failure(str(exc))
        except Exception as exc:  # noqa: BLE001 - tools must never crash the loop
            return ToolResult.failure(f"{type(exc).__name__}: {exc}")

        if isinstance(out, ToolResult):
            return out
        return ToolResult.success("" if out is None else str(out))


# The process-wide registry that core tools register into. FTE-specific tools
# (from ftes/<name>/tools/) are layered on later.
GLOBAL_REGISTRY = ToolRegistry()
tool = GLOBAL_REGISTRY.register
