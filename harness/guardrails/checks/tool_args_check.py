"""Tool-argument screening - ASI02 (tool misuse) / LLM06 (excessive agency).

``tools_check`` gates *which* tool may run; this gates *what is passed to it*. It
activates the profile's declared ``tools.per_tool_arg_validation`` flag (previously
unenforced: nothing read it) by screening tool-call arguments for structurally
dangerous content **before the tool runs** - in code, fail-closed, audited.

Deliberately **generic / structural only** - tenant-specific content denylists
belong in configuration, never in ``harness/``. What it denies:

  * **control / NUL bytes** in any string argument - classic injection, log-forging
    and truncation vectors; never legitimate (tab/newline/carriage-return allowed so
    multi-line ``content`` still passes).
  * **path traversal / absolute / home / UNC paths** in path-typed arguments - the
    file tools are confined to the FTE's scoped workspace, so a ``..`` segment or an
    absolute path is an escape attempt. Defence in depth: the tools also refuse
    escapes, but this denies (and audits) the attempt one layer earlier, at the gate.
  * **oversized arguments** - a single string beyond a hard cap (smuggling / resource
    abuse).

Abstains (returns ``None``) when ``per_tool_arg_validation`` is off, on non-tool-call
kinds, and on tool calls whose arguments are clean - so it never affects anything it
has nothing to say about. Command-injection in *shell* commands stays the domain of
``execution_check`` + the sandbox; this owns tool-call argument content.
"""

from __future__ import annotations

import re

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import TOOL_CALL, Action, Decision, EvalContext

# Argument keys that name a filesystem path (lower-cased match). Path screening is
# applied only to these, so free-form text args (e.g. a file's ``content``) are not
# flagged for containing a "/" or "..".
_PATH_KEYS = {
    "path",
    "paths",
    "file",
    "filepath",
    "file_path",
    "dir",
    "directory",
    "dest",
    "destination",
    "src",
    "source",
    "output",
    "out",
    "filename",
    "name",
}
_MAX_ARG_CHARS = 100_000
_ALLOWED_CONTROL = {"\t", "\n", "\r"}
_WIN_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_SEP = re.compile(r"[\\/]+")


def _has_control(s: str) -> bool:
    for c in s:
        o = ord(c)
        if (o < 0x20 and c not in _ALLOWED_CONTROL) or o == 0x7F:
            return True
    return False


def _unsafe_path(s: str) -> str | None:
    p = s.strip()
    if not p:
        return None
    if ".." in _SEP.split(p):
        return "uses a parent-directory traversal ('..')"
    if p.startswith("/") or p.startswith("~") or p.startswith("\\\\") or _WIN_DRIVE.match(p):
        return "is an absolute, home or UNC path (workspace escape)"
    return None


def _screen(obj: object, key: str = "") -> str | None:
    """First structural problem found in ``obj`` (recursing dicts/lists), else None."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            r = _screen(v, str(k).lower())
            if r:
                return r
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            r = _screen(v, key)  # list items inherit the parent key (e.g. paths=[...])
            if r:
                return r
    elif isinstance(obj, str):
        label = key or "?"
        if len(obj) > _MAX_ARG_CHARS:
            return f"argument '{label}' exceeds the {_MAX_ARG_CHARS}-char limit"
        if _has_control(obj):
            return f"argument '{label}' contains control/NUL bytes"
        if key in _PATH_KEYS:
            pr = _unsafe_path(obj)
            if pr:
                return f"path argument '{label}' {pr}"
    return None


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != TOOL_CALL:
        return None
    if not profile.tools.per_tool_arg_validation:
        return None  # operator turned arg screening off for this profile
    reason = _screen(action.args or {})
    if reason:
        return Decision.deny("ASI02", f"tool '{action.tool or '?'}' {reason}")
    return Decision.allow("ASI02", "tool arguments screened")
