"""Component 4: Environment - disposable Docker sandbox + scope gate (Phase 5)."""

from __future__ import annotations

from harness.environment.sandbox import (
    DockerSandboxRunner,
    ExecResult,
    LocalSandboxRunner,
    Sandbox,
    SandboxRunner,
    program_of,
)
from harness.environment.scope import ScopeAuthorization, ScopeStore

__all__ = [
    "Sandbox",
    "SandboxRunner",
    "LocalSandboxRunner",
    "DockerSandboxRunner",
    "ExecResult",
    "program_of",
    "ScopeStore",
    "ScopeAuthorization",
]
