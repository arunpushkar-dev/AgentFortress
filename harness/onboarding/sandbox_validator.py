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


def _resolve_model(rec: dict):
    """Resolve an imported agent's configured model -> (base_url, model, api_key).

    Returns None when the agent has no usable model configured, so the caller can
    ask the operator to configure one. The key is read from the host env at run
    time and injected into the container; it is never persisted or baked in.
    """
    mc = rec.get("model_config")
    if not mc or not mc.get("model"):
        return None
    from harness.config import load_settings

    s = load_settings()
    name = mc.get("backend", "custom")
    if name == "custom":
        base, key_env = mc.get("base_url"), mc.get("api_key_env")
    else:
        be = s.harness.backends.get(name)
        if be is None:
            return None
        base, key_env = be.base_url, be.api_key_env
    if not base:
        # The OpenAI backend relies on the SDK's default endpoint; make it explicit
        # for the in-container driver. Other backends must declare a base_url.
        if name == "openai":
            base = "https://api.openai.com/v1"
        else:
            return None
    import os

    key = os.environ.get(key_env) if key_env else None
    if key_env and not key:
        return None  # a key is required but not present in the environment
    return base, mc["model"], key or ""


def _docker_client(timeout: int = 180):
    """Docker SDK client with a generous API timeout (prompt runs can be slow)."""
    import docker

    return docker.from_env(timeout=timeout)


def _host_ca_bundle(runtime_dir):
    """Build a PEM of the host's TRUSTED root CAs for the agent's container to
    verify TLS against — exactly what the host already trusts, including a
    corporate/proxy root on TLS-inspecting networks. This is secure: the container
    does real certificate verification; nothing is bypassed. Returns a path or None.

    An operator may override with ``AGENTFORTRESS_AGENT_CA_BUNDLE`` (a PEM path).
    """
    import os
    import ssl

    explicit = os.environ.get("AGENTFORTRESS_AGENT_CA_BUNDLE")
    if explicit and os.path.isfile(explicit):
        return explicit
    parts: list[str] = []
    try:
        import certifi

        parts.append(open(certifi.where(), encoding="utf-8").read())
    except Exception:  # noqa: BLE001
        pass
    # On Windows the corporate/proxy root the host trusts lives in the system store.
    if hasattr(ssl, "enum_certificates"):
        import base64

        for store in ("ROOT", "CA"):
            try:
                for cert, enc, _trust in ssl.enum_certificates(store):
                    if enc == "x509_asn":
                        b64 = base64.encodebytes(cert).decode("ascii")
                        parts.append(
                            "-----BEGIN CERTIFICATE-----\n" + b64 + "-----END CERTIFICATE-----\n"
                        )
            except Exception:  # noqa: BLE001
                pass
    if not parts:
        return None
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        pem = runtime_dir / "ca-bundle.pem"
        pem.write_text("\n".join(parts), encoding="utf-8")
        return str(pem.resolve())
    except OSError:
        return None


def _ensure_image(tenant_id: str, agent_id: str, rec: dict) -> str:
    """Build (or reuse) THIS agent's own image from its generated Dockerfile.

    The image is tagged with a hash of its build context, so regenerating the
    Dockerfile/driver (e.g. after an upgrade) produces a new tag and triggers a
    rebuild instead of silently reusing a stale image.
    """
    import hashlib

    import docker

    from harness.onboarding import docker_gen

    # Always regenerate so the build context reflects the current Dockerfile/driver.
    ctx = docker_gen.write_docker_config(tenant_id, agent_id, rec.get("analysis", {}))
    h = hashlib.sha256()
    for name in ("Dockerfile", "driver.py", "requirements.txt", "package.json"):
        f = ctx / name
        if f.is_file():
            h.update(name.encode())
            h.update(f.read_bytes())
    base = docker_gen.image_tag(tenant_id, agent_id).rsplit(":", 1)[0]
    tag = f"{base}:{h.hexdigest()[:12]}"
    client = _docker_client()
    try:
        client.images.get(tag)  # already built for this exact config — reuse
    except docker.errors.ImageNotFound:
        client.images.build(path=str(ctx.resolve()), tag=tag, rm=True, forcerm=True)
    return tag


def run_agent(tenant_id: str, agent_id: str, message: str = "", *, timeout: int = 60) -> dict:
    """Run an imported agent once **in its own Docker container**.

    Every imported agent runs in the image the Fortress generated for it at import
    (built here and cached, one image per agent). A *prompt-based* agent (Claude
    Code / Codex) is driven by its configured model inside that container; an
    *executable* agent runs its own entrypoint with its source mounted read-only.
    Returns what the agent produced, or a clear message (Docker down, or no model
    configured).
    """
    ok, detail = docker_available()
    if not ok:
        return {"ok": False, "error": f"Live run needs Docker — {detail}. Start Docker Desktop."}
    from harness.onboarding import docker_gen
    from harness.onboarding.registry import AgentRegistry

    rec = AgentRegistry().load(tenant_id, agent_id)
    if rec is None:
        return {"ok": False, "error": "agent not found"}
    a = rec.get("analysis", {})
    # Each agent runs on its OWN host port (assigned/managed by the API), so it is
    # reachable on a port distinct from every other agent.
    port = rec.get("port") if isinstance(rec.get("port"), int) else None
    original = paths.original_dir(tenant_id, agent_id)
    workspace = paths.workspace_dir(tenant_id, agent_id)
    workspace.mkdir(parents=True, exist_ok=True)
    try:
        import docker  # noqa: F401 — imported so docker.errors is available below

        tag = _ensure_image(tenant_id, agent_id, rec)
        prompt_based = docker_gen.is_prompt_based(a)
        # Prompt agents run a bounded web-tool loop (several model calls + fetches),
        # so give them more wall-clock time than a one-shot executable run.
        if prompt_based:
            timeout = max(timeout, 300)
        client = _docker_client(timeout=timeout + 90)
        if prompt_based:
            cfg = _resolve_model(rec)
            if cfg is None:
                return {
                    "ok": False,
                    "error": "This agent has no model configured — configure its model to run it.",
                }
            base, model, key = cfg
            # Tell the driver which of the agent's OWN files compose its system
            # prompt — framework-specific, from the execution adapter, so a Claude
            # Code / Codex / Antigravity agent each loads the right instructions
            # (e.g. Antigravity's .agents/skills/**/SKILL.md). Functionality preserved.
            from harness.onboarding.execution import (
                container_instruction_globs,
                execution_profile,
            )

            instr_globs = container_instruction_globs(execution_profile(a), mount="/agent")
            env = {
                "AF_BASE_URL": base,
                "AF_MODEL": model,
                "AF_API_KEY": key,
                "FORTRESS_INPUT": message,
                "AF_INSTRUCTION_GLOBS": "\n".join(instr_globs),
            }
            vols = {str(original.resolve()): {"bind": "/agent", "mode": "ro"}}
            # Mount the host's trusted CA bundle so TLS is verified against exactly
            # what the host trusts (incl. a corporate proxy CA) — never disabled.
            ca = _host_ca_bundle(paths.agent_runtime_dir(tenant_id, agent_id))
            if ca:
                vols[ca] = {"bind": "/tmp/af-ca.pem", "mode": "ro"}
                env["AF_CA_BUNDLE"] = "/tmp/af-ca.pem"
            if port:
                env["PORT"] = str(port)  # agents that serve read PORT
            container = client.containers.run(
                tag,
                environment=env,
                volumes=vols,
                # Publish the agent's own port so a serving agent is reachable there,
                # distinct from every other agent.
                ports={f"{port}/tcp": port} if port else None,
                network_disabled=False,  # a prompt agent must reach its model endpoint
                cap_drop=["ALL"],
                security_opt=["no-new-privileges"],
                pids_limit=256,
                mem_limit="512m",
                nano_cpus=int(1e9),
                labels={"agentfortress.onboarding": "1"},
                detach=True,
                remove=False,
            )
        else:
            runtime = a.get("runtime", {}).get("primary_language", "") or ""
            entry = a.get("runtime", {}).get("entrypoint", "") or ""
            env = {
                ref["variable_name"]: "sandbox-dummy"
                for ref in a.get("secrets", [])
                if not ref.get("hardcoded_finding")
            }
            env["FORTRESS_INPUT"] = message
            cmd = 'printf %s "$FORTRESS_INPUT" | ' + _command(runtime, entry, timeout)
            container = client.containers.run(
                tag,
                command=["/bin/sh", "-lc", cmd],
                working_dir="/work",
                environment=env,
                volumes={
                    str(original.resolve()): {"bind": "/agent", "mode": "ro"},
                    str(workspace.resolve()): {"bind": "/work", "mode": "rw"},
                },
                tmpfs={"/tmp": ""},
                network_disabled=True,  # no internet for an executable agent run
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
            result = container.wait(timeout=timeout + 30)
            out = container.logs(stdout=True, stderr=False).decode("utf-8", "replace")
            err = container.logs(stdout=False, stderr=True).decode("utf-8", "replace")
        finally:
            container.remove(force=True)
        if out.lstrip().startswith("AGENT_ERROR:"):
            return {"ok": False, "error": out.split("AGENT_ERROR:", 1)[1].strip()[:300]}
        return {
            "ok": True,
            "exit_code": int(result.get("StatusCode", 1)),
            "stdout": out[-6000:],
            "stderr": err[-2000:],
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"sandbox error: {str(exc)[:200]}"}


def make_validator(dynamic: bool, network: str = "observe"):
    """Pick the validator for a validation run (operator's per-run choice)."""
    if dynamic:
        return DockerSandboxValidator(network=network)
    from harness.onboarding.conformance import NullSandboxValidator

    return NullSandboxValidator()
