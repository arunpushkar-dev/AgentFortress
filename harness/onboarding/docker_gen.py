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
PROMPT_DRIVER = r'''"""AgentFortress prompt-agent driver with LIVE WEB TOOLS (runs in the agent's container).

Gives a prompt-based agent (Claude Code / Codex) real web access via a bounded
tool loop: the model can call web_search(query) and web_fetch(url); the driver
executes them and feeds results back, so the agent verifies against current
sources instead of answering from stale training knowledge. All HTTP verifies TLS
against the mounted CA bundle (AF_CA_BUNDLE) — verification is never disabled.
"""
import glob
import html as _html
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

base = (os.environ.get("AF_BASE_URL") or "").rstrip("/")
model = os.environ.get("AF_MODEL") or ""
key = os.environ.get("AF_API_KEY") or ""
task = os.environ.get("FORTRESS_INPUT") or ""
_ca = os.environ.get("AF_CA_BUNDLE") or None

if not base or not model:
    print("AGENT_ERROR: no model is configured for this agent — configure its model to run it.")
    sys.exit(2)


def _ctx():
    return ssl.create_default_context(cafile=_ca) if _ca else ssl.create_default_context()


def _http_get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (AgentFortress)"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx()) as r:
        raw = r.read()
    return raw.decode("utf-8", "replace")


def web_search(query):
    """Top web results (title + real URL) via DuckDuckGo's HTML endpoint (no key)."""
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query or "")
    page = _http_get(url)
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        href = _html.unescape(m.group(1))
        mm = re.search(r"[?&]uddg=([^&]+)", href)
        if mm:
            href = urllib.parse.unquote(mm.group(1))
        title = re.sub("<[^>]+>", "", m.group(2)).strip()
        out.append({"title": title[:160], "url": href})
        if len(out) >= 8:
            break
    return out or [{"note": "no results found"}]


def web_fetch(url):
    """Readable text of a web page (scripts/styles/tags stripped), truncated."""
    page = _http_get(url)
    page = re.sub(r"<script.*?</script>", " ", page, flags=re.S | re.I)
    page = re.sub(r"<style.*?</style>", " ", page, flags=re.S | re.I)
    text = re.sub("<[^>]+>", " ", page)
    text = _html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:6000]


# The agent's OWN instructions, read from its (read-only) mounted source. Which
# files compose the system prompt is framework-specific and supplied by the
# Fortress execution adapter via AF_INSTRUCTION_GLOBS (newline-separated, already
# mapped onto the /agent mount). Falls back to the cross-tool default set so an
# older image or an unknown framework still loads something sensible.
_glob_env = (os.environ.get("AF_INSTRUCTION_GLOBS") or "").strip()
if _glob_env:
    _patterns = [g.strip() for g in _glob_env.splitlines() if g.strip()]
else:
    _patterns = [
        "/agent/.claude/agents/*.md", "/agent/.claude/agents/*.markdown",
        "/agent/.codex/**/*.md", "/agent/CLAUDE.md", "/agent/AGENTS.md",
        "/agent/README.md",
    ]
parts = []
_seen = set()
for pat in _patterns:
    for p in sorted(glob.glob(pat, recursive=True)):
        if p in _seen:
            continue
        _seen.add(p)
        try:
            parts.append(open(p, encoding="utf-8").read())
        except Exception:
            pass
system = "\n\n".join(p for p in parts if p and p.strip()) or "You are a helpful agent."
system += (
    "\n\n## Live tools\nYou have working web access: web_search(query) returns current "
    "results, and web_fetch(url) returns a page's text. USE them to verify facts against "
    "current, official sources before answering. Never say information is unavailable "
    "without searching first."
)

TOOLS = [
    {"type": "function", "function": {
        "name": "web_search",
        "description": "Search the live web; returns current top results with titles and URLs.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}},
                       "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "web_fetch",
        "description": "Fetch and return the readable text of a web page URL.",
        "parameters": {"type": "object", "properties": {"url": {"type": "string"}},
                       "required": ["url"]}}},
]


def chat(messages, tools=None):
    body = {"model": model, "messages": messages}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    with urllib.request.urlopen(req, timeout=180, context=_ctx()) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def responses_web(sysmsg, tsk):
    """OpenAI's built-in, server-side web search (reliable, not bot-blocked)."""
    for tool in ("web_search", "web_search_preview"):
        body = {"model": model, "instructions": sysmsg, "input": tsk, "tools": [{"type": tool}]}
        req = urllib.request.Request(
            base + "/responses",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        try:
            with urllib.request.urlopen(req, timeout=180, context=_ctx()) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            txt = d.get("output_text") or ""
            if not txt:
                for o in d.get("output", []):
                    for c in (o.get("content") or []):
                        if c.get("type") == "output_text":
                            txt += c.get("text", "")
            if txt.strip():
                return txt
        except urllib.error.HTTPError as e:
            if e.code == 400:
                continue  # try the other tool name
            raise
    return None


messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
try:
    # Prefer the provider's built-in web search (reliable, server-side) on OpenAI;
    # fall back to the keyless web_search/web_fetch tool loop for other providers.
    if "openai.com" in base:
        got = responses_web(system, task)
        if got:
            print(got)
            sys.exit(0)
    final = None
    for _ in range(6):  # bounded tool loop
        msg = chat(messages, tools=TOOLS)["choices"][0]["message"]
        calls = msg.get("tool_calls")
        if not calls:
            final = msg.get("content") or ""
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for tc in calls:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except Exception:
                args = {}
            try:
                if fn.get("name") == "web_search":
                    res = json.dumps(web_search(args.get("query", "")))
                elif fn.get("name") == "web_fetch":
                    res = web_fetch(args.get("url", ""))
                else:
                    res = "unknown tool"
            except Exception as e:  # noqa: BLE001 — a tool failure must not crash the loop
                res = "tool error: " + str(e)[:200]
            messages.append({"role": "tool", "tool_call_id": tc.get("id"), "content": res[:6000]})
    print(final if final else "(no answer)")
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
    """A prompt-based agent (Claude Code / Codex / Antigravity / …) is instructions
    + tools, not a runnable program — it is driven by an LLM rather than executed
    directly. Delegates to the per-framework execution-adapter registry
    (`execution.py`) so adding a framework is a drop-in, not an edit here."""
    from harness.onboarding.execution import execution_profile

    return execution_profile(analysis).is_prompt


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
