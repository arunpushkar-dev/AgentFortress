"""Component 2 (Tools) tests - Phase 2. Offline."""

from __future__ import annotations

from harness.tools import GLOBAL_REGISTRY, ToolContext, ToolRegistry
from harness.tools.base import ToolResult
from harness.tools.registry import build_tool


def _ctx(tmp_path) -> ToolContext:
    return ToolContext(workspace=tmp_path)


# --- schema generation ----------------------------------------------------- #


def test_schema_auto_generated_from_signature():
    def sample(ctx: ToolContext, path: str, count: int = 3) -> ToolResult:
        """Do a sample thing."""
        return ToolResult.success("x")

    t = build_tool(sample)
    schema = t.json_schema()
    assert schema["name"] == "sample"
    assert schema["description"] == "Do a sample thing."
    assert schema["parameters"]["properties"]["path"]["type"] == "string"
    assert schema["parameters"]["properties"]["count"]["type"] == "integer"
    assert schema["parameters"]["required"] == ["path"]  # count has a default
    assert t.wants_context is True  # ctx is hidden from the model


def test_arg_validation_rejects_unknown_and_missing():
    def sample(path: str) -> ToolResult:
        """S."""
        return ToolResult.success("x")

    reg = ToolRegistry()
    reg.add(build_tool(sample))
    ctx = ToolContext(workspace=".")  # type: ignore[arg-type]
    assert reg.execute("sample", {"nope": 1}, ctx).ok is False
    assert reg.execute("sample", {}, ctx).error.startswith("missing required")


# --- core file tools ------------------------------------------------------- #


def test_write_read_list_roundtrip(tmp_path):
    ctx = _ctx(tmp_path)
    assert GLOBAL_REGISTRY.execute("write", {"path": "a.txt", "content": "hi"}, ctx).ok
    r = GLOBAL_REGISTRY.execute("read", {"path": "a.txt"}, ctx)
    assert r.ok and r.content == "hi"
    listing = GLOBAL_REGISTRY.execute("list", {"path": "."}, ctx)
    assert "a.txt" in listing.content


def test_path_escape_refused(tmp_path):
    ctx = _ctx(tmp_path)
    r = GLOBAL_REGISTRY.execute("read", {"path": "../secret"}, ctx)
    assert r.ok is False
    assert "escapes the workspace" in r.error


def test_bash_refused_without_sandbox(tmp_path):
    # With no sandbox attached to the context, bash refuses (shell never runs
    # in the control plane). See test_e2e_phase5 for the sandboxed path.
    r = GLOBAL_REGISTRY.execute("bash", {"command": "echo hi"}, _ctx(tmp_path))
    assert r.ok is False
    assert "no sandbox" in r.error.lower()


def test_missing_tool_and_exception_capture(tmp_path):
    ctx = _ctx(tmp_path)
    assert GLOBAL_REGISTRY.execute("nope", {}, ctx).ok is False
    # read of a non-existent file returns a clean ToolError result, not a crash.
    r = GLOBAL_REGISTRY.execute("read", {"path": "missing.txt"}, ctx)
    assert r.ok is False and "not found" in r.error


def test_duplicate_registration_rejected():
    reg = ToolRegistry()

    @reg.register
    def dup() -> ToolResult:
        """d."""
        return ToolResult.success("x")

    try:
        reg.register(lambda: None, name="dup")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_core_tools_present():
    for name in ["read", "write", "list", "bash", "http_get", "dns_lookup"]:
        assert GLOBAL_REGISTRY.has(name)
