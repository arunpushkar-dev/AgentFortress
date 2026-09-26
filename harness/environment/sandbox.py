"""Component 4: the Environment - a disposable, bounded execution sandbox.

Untrusted agent code (shell commands) runs ONLY here, never in the control
plane. Two runners implement the same tiny contract:

  * ``DockerSandboxRunner`` - the real thing: a disposable container per session,
    a bind-mounted scoped workspace, no ambient network unless the egress policy
    allows it, labelled for orphan cleanup. This is the production boundary.
  * ``LocalSandboxRunner`` - a DEV/TEST fallback that runs commands in a subprocess
    inside the workspace. It is NOT an isolation boundary; it exists so the
    execution guardrails and tool wiring can be exercised offline. The fortress
    never uses it implicitly - a caller must choose it explicitly.

Regardless of runner, the shell allow/deny wall is enforced in code before any
command runs (ASI05), and the guardrail engine's execution_check mirrors it for
the audit trail.
"""

from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from harness.guardrails.profiles import ExecutionRules


@dataclass
class ExecResult:
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    blocked: bool = False
    reason: str = ""

    @property
    def ok(self) -> bool:
        return not self.blocked and self.exit_code == 0


def program_of(command: str) -> str:
    """The base program name of a shell command (the token the allow/deny list checks)."""
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    if not parts:
        return ""
    return Path(parts[0]).name


class SandboxRunner(Protocol):
    def run(self, command: str, workspace: Path, timeout: int) -> ExecResult: ...


class LocalSandboxRunner:
    """DEV/TEST ONLY. Runs the command in a subprocess in the workspace.

    Not an isolation boundary - do not use for genuinely untrusted code. Present
    so the execution guardrails and bash tool can be tested without Docker.
    """

    def run(self, command: str, workspace: Path, timeout: int) -> ExecResult:
        try:
            proc = subprocess.run(
                command,
                shell=True,  # noqa: S602 - dev fallback only; real isolation is Docker
                cwd=str(workspace),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return ExecResult(exit_code=124, stderr=f"timeout after {timeout}s")
        return ExecResult(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)


class DockerSandboxRunner:
    """Runs each command in a disposable, labelled container with a bind-mounted workspace."""

    LABEL = "agentfortress.sandbox"
    IMAGE = "agentfortress-sandbox:latest"

    def __init__(self, image: str | None = None, network_disabled: bool = True) -> None:
        self.image = image or self.IMAGE
        self.network_disabled = network_disabled

    def run(self, command: str, workspace: Path, timeout: int) -> ExecResult:
        try:
            import docker
        except ImportError:
            return ExecResult(1, blocked=True, reason="docker SDK not installed")
        try:
            client = docker.from_env()
            container = client.containers.run(
                self.image,
                command=["/bin/sh", "-lc", command],
                working_dir="/work",
                volumes={str(workspace.resolve()): {"bind": "/work", "mode": "rw"}},
                network_disabled=self.network_disabled,
                labels={self.LABEL: "1"},
                mem_limit="512m",
                detach=True,
                remove=False,
            )
            try:
                result = container.wait(timeout=timeout)
                stdout = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
                stderr = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
                return ExecResult(int(result.get("StatusCode", 1)), stdout, stderr)
            finally:
                container.remove(force=True)
        except Exception as exc:  # noqa: BLE001 - surface any docker/transport error
            return ExecResult(1, blocked=True, reason=f"sandbox error: {exc}")

    @classmethod
    def cleanup_orphans(cls) -> int:
        """Remove any leftover sandbox containers (crash recovery). Returns count removed."""
        try:
            import docker
        except ImportError:
            return 0
        client = docker.from_env()
        containers = client.containers.list(all=True, filters={"label": cls.LABEL})
        for c in containers:
            c.remove(force=True)
        return len(containers)


class Sandbox:
    """Enforces the execution wall, then delegates to a runner. Disposable per session."""

    def __init__(self, rules: ExecutionRules, runner: SandboxRunner, *, timeout: int = 60) -> None:
        self.rules = rules
        self.runner = runner
        self.timeout = timeout

    def exec(self, command: str) -> ExecResult:
        program = program_of(command)
        # Hard wall (ASI05): deny-list wins, then allow-list gates the rest.
        if program in self.rules.shell_denylist:
            return ExecResult(1, blocked=True, reason=f"program '{program}' is deny-listed")
        if self.rules.shell_allowlist and program not in self.rules.shell_allowlist:
            return ExecResult(
                1, blocked=True, reason=f"program '{program}' is not on the shell allow-list"
            )
        return self.runner.run(command, self._workspace, self.timeout)

    # workspace is set by the runtime when the sandbox is attached to a ToolContext.
    _workspace: Path = Path(".")

    def bind(self, workspace: Path) -> Sandbox:
        self._workspace = workspace
        return self
