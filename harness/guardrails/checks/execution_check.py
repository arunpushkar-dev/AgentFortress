"""Execution check - ASI05 (unexpected code execution / RCE).

For a sandbox command: enforce the shell allow/deny lists (deny wins) and refuse
execution outright if the profile requires a sandbox but none is attached.
"""

from __future__ import annotations

from harness.guardrails.profiles import GuardrailProfile
from harness.guardrails.types import SANDBOX_COMMAND, Action, Decision, EvalContext


def _program(command: str) -> str:
    import shlex
    from pathlib import Path

    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    return Path(parts[0]).name if parts else ""


def check(action: Action, profile: GuardrailProfile, ctx: EvalContext) -> Decision | None:
    if action.kind != SANDBOX_COMMAND:
        return None
    ex = profile.execution
    if ex.sandbox_required and not action.meta.get("sandbox_present", False):
        return Decision.deny("ASI05", "execution requires a sandbox but none is attached")
    program = _program(action.command or "")
    if program in ex.shell_denylist:
        return Decision.deny("ASI05", f"program '{program}' is deny-listed")
    if ex.shell_allowlist and program not in ex.shell_allowlist:
        return Decision.deny("ASI05", f"program '{program}' is not on the shell allow-list")
    return Decision.allow("ASI05", f"program '{program}' permitted")
