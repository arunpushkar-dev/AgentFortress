"""Per-agent Docker configuration — generated at import, used at run.

The product rule: **every imported agent runs in its OWN Docker.** When an agent
is imported, the Fortress generates a Docker configuration tailored to it (from
its analysed runtime / framework / dependencies) and writes it under the agent's
*runtime* directory — never the sealed, read-only source. At run time the Fortress
builds that image (cached, one per agent) and runs the agent in its own hardened
container.

Two shapes of agent:
  * **executable** agents (python/node/…): the image installs their declared
    dependencies; the agent's own entrypoint runs, source mounted read-only.
  * **prompt-based** agents (Claude Code / Codex — instructions + tools, not a
    program): the image carries a tiny dependency-free *driver* that reads the
    agent's own instructions from the mounted source and the task from
    ``FORTRESS_INPUT``, calls the agent's configured (OpenAI-compatible) model,
    and prints the result. Model credentials are injected at RUN time, never
    baked into the image.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.onboarding import paths

# --------------------------------------------------------------------------- #
# The prompt-agent driver (stdlib only; no pip install needed at build time).
# --------------------------------------------------------------------------- #
PROMPT_DRIVER = r'''"""AgentFortress prompt-agent driver (runs inside the agent's own container)."""
import glob
import json
import os
import ssl
import sys
import urllib.error
import urllib.request

base = (os.environ.get("AF_BASE_URL") or "").rstrip("/")
model = os.environ.get("AF_MODEL") or ""
key = os.environ.get("AF_API_KEY") or ""
task = os.environ.get("FORTRESS_INPUT") or ""

if not base or not model:
    print("AGENT_ERROR: no model is configured for this agent — configure its model to run it.")
    sys.exit(2)

# The agent's OWN instructions, read from its (read-only) mounted source.
parts = []
for pat in ("/agent/.claude/agents/*.md", "/agent/.claude/agents/*.markdown",
            "/agent/.codex/**/*.md"):
    for p in sorted(glob.glob(pat, recursive=True)):
        try:
            parts.append(open(p, encoding="utf-8").read())
        except Exception:
            pass
for extra in ("/agent/CLAUDE.md", "/agent/AGENTS.md", "/agent/README.md"):
    try:
        parts.append(open(extra, encoding="utf-8").read())
    except Exception:
        pass
system = "\n\n".join(p for p in parts if p and p.strip()) or "You are a helpful agent."

payload = json.dumps({
    "model": model,
    "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": task},
    ],
    "temperature": 0.3,
}).encode("utf-8")


# Verify TLS against the trusted CA set. AF_CA_BUNDLE (a PEM mounted by the
# Fortress) lets the operator add their corporate/proxy root CA so the agent
# connects securely on TLS-inspecting networks. We never disable verification.
_ca = os.environ.get("AF_CA_BUNDLE") or None
try:
    ctx = ssl.create_default_context(cafile=_ca) if _ca else ssl.create_default_context()
    req = urllib.request.Request(
        base + "/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    with urllib.request.urlopen(req, timeout=150, context=ctx) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    print(data["choices"][0]["message"]["content"])
except urllib.error.URLError as e:  # noqa: BLE001
    reason = getattr(e, "reason", None)
    if isinstance(reason, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(e):
        print(
            "AGENT_ERROR: TLS verification failed reaching the model endpoint — your "
            "network appears to inspect TLS. Add your corporate/proxy root CA to the "
            "Fortress (AGENTFORTRESS_AGENT_CA_BUNDLE) so the agent can connect securely."
        )
    else:
        print("AGENT_ERROR:", str(e)[:400])
    sys.exit(1)
except Exception as e:  # noqa: BLE001
    print("AGENT_ERROR:", str(e)[:400])
    sys.exit(1)
'''

_PY_IMAGE = "python:3.12-slim"
_NODE_IMAGE = "node:20-slim"


def is_prompt_based(analysis: dict[str, Any]) -> bool:
    """A prompt-based agent (Claude Code / Codex) is instructions + tools, not a
    runnable program — it is driven by an LLM rather than executed directly."""
    fw = (analysis.get("framework") or {}).get("framework", "") or ""
    rt = (analysis.get("runtime") or {}).get("primary_language", "") or ""
    return fw in ("claude_code", "codex") or rt in ("claude-code", "codex")


def image_tag(tenant_id: str, agent_id: str) -> str:
    """The agent's own image tag — one image per agent."""
    safe = f"{tenant_id}-{agent_id}".lower().replace("_", "-").replace(" ", "-")
    return f"agentfortress/agent-{safe}:latest"


def generate_dockerfile(analysis: dict[str, Any]) -> str:
    """Render a Dockerfile for this agent from its analysis (deterministic)."""
    rt = (analysis.get("runtime") or {}).get("primary_language", "") or ""
    if is_prompt_based(analysis):
        return (
            "# Auto-generated by AgentFortress — prompt-based agent runner.\n"
            f"FROM {_PY_IMAGE}\n"
            "WORKDIR /run\n"
            "COPY driver.py /run/driver.py\n"
            'ENTRYPOINT ["python", "/run/driver.py"]\n'
        )
    if rt == "python":
        return (
            "# Auto-generated by AgentFortress — python agent environment.\n"
            f"FROM {_PY_IMAGE}\n"
            "WORKDIR /agent\n"
            "COPY requirements.txt /tmp/requirements.txt\n"
            "RUN pip install --no-cache-dir -r /tmp/requirements.txt 2>/dev/null || true\n"
        )
    if rt in ("javascript", "typescript"):
        return (
            "# Auto-generated by AgentFortress — node agent environment.\n"
            f"FROM {_NODE_IMAGE}\n"
            "WORKDIR /agent\n"
            "COPY package.json /tmp/package.json\n"
            "RUN cd /tmp && npm install --silent 2>/dev/null || true\n"
        )
    # Generic fallback: a clean base the agent's entrypoint can run in.
    return (
        "# Auto-generated by AgentFortress — generic agent environment.\n"
        f"FROM {_PY_IMAGE}\nWORKDIR /agent\n"
    )


def docker_dir(tenant_id: str, agent_id: str) -> Path:
    return paths.agent_runtime_dir(tenant_id, agent_id) / "docker"


def write_docker_config(tenant_id: str, agent_id: str, analysis: dict[str, Any]) -> Path:
    """Write the agent's Dockerfile (+ build context) under its runtime dir.

    Returns the docker build-context directory. Never touches the sealed source.
    """
    d = docker_dir(tenant_id, agent_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "Dockerfile").write_text(generate_dockerfile(analysis), encoding="utf-8")
    if is_prompt_based(analysis):
        (d / "driver.py").write_text(PROMPT_DRIVER, encoding="utf-8")
    else:
        # Make the COPY'd dependency manifests available in the build context
        # (empty placeholder when the agent ships none, so the build never fails).
        orig = paths.original_dir(tenant_id, agent_id)
        for name in ("requirements.txt", "package.json"):
            src = orig / name
            text = ""
            if src.is_file():
                try:
                    text = src.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    text = ""
            (d / name).write_text(text, encoding="utf-8")
    return d
