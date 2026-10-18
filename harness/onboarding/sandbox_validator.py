"""Dynamic sandbox validation — optionally RUN the imported agent and watch it.

Opt-in and Docker-gated. When an operator chooses "run in a secure sandbox", this
validator boots the agent's **original entrypoint** inside a disposable, locked-down
Docker container (no production secrets, source mounted read-only, CPU/memory/time
limits, no Docker socket), observes what it actually does (exit status, files it
writes, and — via the egress proxy — which hosts/models it tries to reach), and
compares that to the static analysis to flag a **behaviour mismatch**. It never
modifies the agent; it adapts the environment around it.

If Docker is not available it degrades gracefully: it runs the same static
conformance checks as the default and clearly reports that the live run did not
happen. Phases:
  * Phase 1 — run the agent, observe exit/stdout/stderr + filesystem writes.
  * Phase 2 — route HTTP(S) through :class:`EgressLogProxy` to observe (and deny)
    outbound destinations, then compare to the statically-declared network set.
"""

from __future__ import annotations

from harness.onboarding import paths
from harness.onboarding.conformance import ConformanceResult, static_conformance
from harness.onboarding.egress_proxy import EgressLogProxy
from harness.onboarding.models import Conformance

# runtime (primary_language) -> a base image that can run it.
DEFAULT_IMAGE_MAP = {
    "python": "python:3.12-slim",
    "javascript": "node:20-slim",
    "typescript": "node:20-slim",
    "go": "golang:1.22-alpine",
    "ruby": "ruby:3.3-slim",
}


def docker_available() -> tuple[bool, str]:
    """Return (available, detail). False (never raises) when the daemon is down."""
    try:
        import docker
    except ImportError:
        return False, "docker SDK not installed"
    try:
        client = docker.from_env()
        info = client.version()
        return True, str(info.get("Version", "unknown"))
    except Exception as exc:  # noqa: BLE001 — daemon not running / not reachable
        return False, f"Docker not reachable ({str(exc)[:80]})"


def compare_dynamic(analysis, observed_hosts, fs_writes, exit_code) -> dict:
    """Pure comparison of what the agent DID vs. what static analysis expected."""
    static_hosts = sorted({n.destination for n in getattr(analysis, "network", [])})
    static_caps = {c.name for c in getattr(analysis, "capabilities", [])}
    observed = sorted({h for h in observed_hosts})
    new_hosts = sorted(set(observed) - set(static_hosts))
    confirmed = sorted(set(observed) & set(static_hosts))
    unobserved = sorted(set(static_hosts) - set(observed))
    wrote_files = bool(fs_writes)
    mismatch = bool(new_hosts) or (wrote_files and "filesystem.write" not in static_caps)
    return {
        "exit_code": exit_code,
        "observed_destinations": observed,
        "confirmed_destinations": confirmed,  # declared AND observed
        "new_destinations": new_hosts,  # observed but NOT declared → review
        "unobserved_destinations": unobserved,  # declared but not seen this run
        "filesystem_writes": sorted(fs_writes)[:50],
        "behaviour_mismatch": mismatch,
    }


def _command(runtime: str, entrypoint: str, timeout: int) -> str:
    # Run from a WRITABLE copy in /work so deps can install and the agent can write,
    # while /agent (the sealed source) stays read-only. `timeout` bounds the run.
    copy = "cp -a /agent/. /work/ 2>/dev/null; cd /work;"
    if runtime == "python":
        return f"{copy} pip install -q -r requirements.txt 2>/dev/null; timeout {timeout} python {entrypoint or 'app.py'}"
    if runtime in ("javascript", "typescript"):
        return f"{copy} (npm install --silent 2>/dev/null || true); timeout {timeout} node {entrypoint or 'index.js'}"
    return f"{copy} timeout {timeout} sh -lc '{entrypoint or 'true'}'"


class NullSandboxValidatorInfo:
    """Marker: dynamic run not attempted (static only)."""


class DockerSandboxValidator:
    """Runs the agent in Docker (opt-in) and reports observed behaviour."""

    name = "docker_sandbox"

    def __init__(
        self,
        *,
        network: str = "observe",  # "observe" (proxy-logged, denied) | "deny" (no net)
        timeout: int = 60,
        memory: str = "512m",
        cpus: float = 1.0,
        image_map: dict | None = None,
    ) -> None:
        self.network = network
        self.timeout = timeout
        self.memory = memory
        self.cpus = cpus
        self.image_map = image_map or DEFAULT_IMAGE_MAP

    def validate(self, txn) -> ConformanceResult:
        res = static_conformance(txn)  # the floor always runs
        ok, detail = docker_available()
        if not ok:
            res.dynamic_performed = False
            res.observations = {"dynamic": [f"not run — {detail}. Start Docker to enable."]}
            return res
        try:
            self._run(txn, res)
        except Exception as exc:  # noqa: BLE001 — a sandbox failure must not crash validation
            res.dynamic_performed = False
            res.observations = {"dynamic": [f"sandbox error: {str(exc)[:160]}"]}
        return res

    def _run(self, txn, res: ConformanceResult) -> None:
        import docker

        a = txn.analysis
        runtime = getattr(a.runtime, "primary_language", "") or ""
        entry = getattr(a.runtime, "entrypoint", "") or ""
        image = self.image_map.get(runtime, "python:3.12-slim")

        original = paths.original_dir(txn.tenant_id, txn.agent_id)
        workspace = paths.workspace_dir(txn.tenant_id, txn.agent_id)
        workspace.mkdir(parents=True, exist_ok=True)
        for p in list(workspace.iterdir()):  # fresh workspace so writes are attributable
            (p.unlink() if p.is_file() else __import__("shutil").rmtree(p, ignore_errors=True))

        # dummy (never production) secrets so the agent can initialise
        env = {
            ref.variable_name: "sandbox-dummy"
            for ref in getattr(a, "secrets", [])
            if not getattr(ref, "hardcoded_finding", False)
        }
        proxy = None
        network_disabled = True
        extra_hosts = {}
        if self.network == "observe":
            proxy = EgressLogProxy()
            port = proxy.start()
            env.update(
                {
                    "HTTP_PROXY": f"http://host.docker.internal:{port}",
                    "HTTPS_PROXY": f"http://host.docker.internal:{port}",
                    "http_proxy": f"http://host.docker.internal:{port}",
                    "https_proxy": f"http://host.docker.internal:{port}",
                }
            )
            network_disabled = False
            extra_hosts = {"host.docker.internal": "host-gateway"}

        try:
            client = docker.from_env()
            container = client.containers.run(
                image,
                command=["/bin/sh", "-lc", _command(runtime, entry, self.timeout)],
                working_dir="/work",
                environment=env,
                volumes={
                    str(original.resolve()): {"bind": "/agent", "mode": "ro"},  # sealed, read-only
                    str(workspace.resolve()): {"bind": "/work", "mode": "rw"},
                },
                tmpfs={"/tmp": ""},
                network_disabled=network_disabled,
                extra_hosts=extra_hosts or None,
                cap_drop=["ALL"],
                security_opt=["no-new-privileges"],
                pids_limit=128,
                mem_limit=self.memory,
                nano_cpus=int(self.cpus * 1e9),
                labels={"agentfortress.onboarding": "1"},
                detach=True,
                remove=False,
            )
            try:
                result = container.wait(timeout=self.timeout + 15)
                exit_code = int(result.get("StatusCode", 1))
                stdout = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
                stderr = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
            finally:
                container.remove(force=True)
        finally:
            if proxy is not None:
                proxy.stop()

        fs_writes = [
            p.relative_to(workspace).as_posix() for p in workspace.rglob("*") if p.is_file()
        ]
        observed_hosts = proxy.hosts() if proxy is not None else []
        cmp = compare_dynamic(a, observed_hosts, fs_writes, exit_code)
        res.dynamic_performed = True
        res.observations = {
            "network_mode": self.network,
            "exit_code": exit_code,
            "stdout_tail": stdout[-800:],
            "stderr_tail": stderr[-800:],
            **cmp,
        }
        if cmp["behaviour_mismatch"]:
            res.agent = _downgrade(res.agent, Conformance.COMPATIBLE_WITH_RESTRICTIONS)
            if cmp["new_destinations"]:
                res.restrictions.append(
                    "BEHAVIOUR_MISMATCH: agent reached undeclared host(s): "
                    + ", ".join(cmp["new_destinations"][:5])
                )
            if cmp["filesystem_writes"] and "filesystem.write" not in {
                c.name for c in a.capabilities
            }:
                res.restrictions.append(
                    "BEHAVIOUR_MISMATCH: agent wrote files not indicated by static analysis"
                )


def _downgrade(cur, to):
    order = {
        Conformance.COMPATIBLE: 0,
        Conformance.COMPATIBLE_WITH_RESTRICTIONS: 1,
        Conformance.INCOMPATIBLE: 2,
    }
    return to if order[to] > order[cur] else cur


def run_agent(tenant_id: str, agent_id: str, message: str = "", *, timeout: int = 60) -> dict:
    """Run an imported agent once in the secure sandbox with ``message`` as input.

    This is how you "talk to" an imported agent: it is an external program, so the
    Fortress runs its original entrypoint in a disposable, locked-down container
    (source read-only, no internet, no real keys, limits) with the message in the
    ``FORTRESS_INPUT`` env var and on stdin, and returns what the agent prints.
    Docker-gated; returns a clear message when Docker isn't running.
    """
    ok, detail = docker_available()
    if not ok:
        return {"ok": False, "error": f"Live run needs Docker — {detail}. Start Docker Desktop."}
    from harness.onboarding.registry import AgentRegistry

    rec = AgentRegistry().load(tenant_id, agent_id)
    if rec is None:
        return {"ok": False, "error": "agent not found"}
    a = rec["analysis"]
    runtime = a["runtime"]["primary_language"] or ""
    entry = a["runtime"]["entrypoint"] or ""
    image = DEFAULT_IMAGE_MAP.get(runtime, "python:3.12-slim")
    original = paths.original_dir(tenant_id, agent_id)
    workspace = paths.workspace_dir(tenant_id, agent_id)
    workspace.mkdir(parents=True, exist_ok=True)
    env = {
        ref["variable_name"]: "sandbox-dummy"
        for ref in a.get("secrets", [])
        if not ref.get("hardcoded_finding")
    }
    env["FORTRESS_INPUT"] = message
    # feed the message on stdin too, then run the original entrypoint (best-effort)
    cmd = 'printf %s "$FORTRESS_INPUT" | ' + _command(runtime, entry, timeout)
    try:
        import docker

        client = docker.from_env()
        container = client.containers.run(
            image,
            command=["/bin/sh", "-lc", cmd],
            working_dir="/work",
            environment=env,
            volumes={
                str(original.resolve()): {"bind": "/agent", "mode": "ro"},
                str(workspace.resolve()): {"bind": "/work", "mode": "rw"},
            },
            tmpfs={"/tmp": ""},
            network_disabled=True,  # no internet for a chat/run
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            pids_limit=128,
            mem_limit="512m",
            nano_cpus=int(1e9),
            labels={"agentfortress.onboarding": "1"},
            detach=True,
            remove=False,
        )
        try:
            result = container.wait(timeout=timeout + 15)
            out = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
            err = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
        finally:
            container.remove(force=True)
        return {
            "ok": True,
            "exit_code": int(result.get("StatusCode", 1)),
            "stdout": out[-4000:],
            "stderr": err[-2000:],
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"sandbox error: {str(exc)[:160]}"}


def make_validator(dynamic: bool, network: str = "observe"):
    """Pick the validator for a validation run (operator's per-run choice)."""
    if dynamic:
        return DockerSandboxValidator(network=network)
    from harness.onboarding.conformance import NullSandboxValidator

    return NullSandboxValidator()
