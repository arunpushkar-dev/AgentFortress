"""AgentFortress :: FastAPI backend (Phase 10).

Exposes the fortress over HTTP for the web UI. The SAME guardrail engine runs
server-side - the client is never trusted. Read endpoints surface the fortress
state (FTEs, guardrails, matrix, audit, findings, traces); action endpoints
authorize scopes, validate agent imports, run evals, and run a live session
(streamed over SSE).

Run: ``uvicorn api.main:app --reload`` (or via docker compose). The bundled
static dashboard is served at ``/``; a built React SPA (web/dist) is served if
present.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from harness.config import REPO_ROOT, load_settings
from harness.fte import FTERegistry
from harness.fte.manifest import ManifestError
from harness.observability.audit import AuditLedger

app = FastAPI(title="AgentFortress", version="0.1.0")

ENGAGEMENTS_DIR = REPO_ROOT / ".harness" / "engagements"
STATIC_DIR = Path(__file__).resolve().parent / "static"
WEB_DIST = REPO_ROOT / "web" / "dist"
ICONS_DIR = REPO_ROOT / "icons"
FTE_ICONS_FILE = REPO_ROOT / ".harness" / "fte_icons.json"

# Serve the icon library (robot avatars) so the UI can show + change agent icons.
if ICONS_DIR.exists():
    app.mount("/icons", StaticFiles(directory=str(ICONS_DIR)), name="icons")


def _settings():
    return load_settings()


# --------------------------------------------------------------------------- #
# Agent icons: a library of image files + a per-FTE override the user can set.
# --------------------------------------------------------------------------- #


def _available_icons() -> list[str]:
    if not ICONS_DIR.exists():
        return []
    exts = {".png", ".svg", ".jpg", ".jpeg", ".webp", ".gif"}
    return sorted(p.name for p in ICONS_DIR.iterdir() if p.suffix.lower() in exts)


def _icon_map() -> dict[str, str]:
    """The persisted folder -> icon assignment (both user choices and auto defaults)."""
    if FTE_ICONS_FILE.exists():
        return json.loads(FTE_ICONS_FILE.read_text(encoding="utf-8"))
    return {}


def _save_icon_map(data: dict[str, str]) -> None:
    FTE_ICONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    FTE_ICONS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _save_icon_override(folder: str, icon_file: str) -> None:
    data = _icon_map()
    data[folder] = icon_file
    _save_icon_map(data)


def assign_icons(folders: list[str], icons: list[str]) -> dict[str, str]:
    """Return each folder's icon, assigning a default ONCE and persisting it.

    Once a folder has an assignment (a user choice or a previously-assigned
    default), it never changes on its own - not even when new icons are added to
    the library. Only :func:`set_icon` (a user action) changes an assignment.
    Newly discovered agents get the first still-unused icon so avatars stay
    distinct where possible.
    """
    mapping = _icon_map()
    if not icons:
        return {f: mapping.get(f) for f in folders if mapping.get(f)}

    changed = False
    used = {v for v in mapping.values() if v in icons}
    for folder in folders:
        current = mapping.get(folder)
        if current in icons:  # keep existing (user choice or prior default)
            continue
        free = [ic for ic in icons if ic not in used]
        chosen = free[0] if free else icons[folders.index(folder) % len(icons)]
        mapping[folder] = chosen
        used.add(chosen)
        changed = True
    if changed:
        try:
            _save_icon_map(mapping)  # persist so defaults are sticky
        except OSError:
            pass  # a read must never fail because the assignment couldn't be saved
    return mapping


# --------------------------------------------------------------------------- #
# Read endpoints
# --------------------------------------------------------------------------- #


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/fortress")
def fortress() -> dict:
    s = _settings()
    f = s.harness.fortress
    return {
        "name": f.name,
        "default_guardrail_profile": f.default_guardrail_profile,
        "require_scope_authorization": f.require_scope_authorization,
        "step_budget": s.harness.loop.step_budget,
        "delegation_depth_max": s.harness.loop.delegation_depth_max,
    }


@app.get("/api/backends")
def backends() -> list[dict]:
    s = _settings()
    return [
        {
            "id": name,
            "label": be.label,
            "default_model": be.default_model,
            "base_url": be.base_url,
            "key_present": be.key_present(),
        }
        for name, be in s.harness.backends.items()
    ]


@app.get("/api/ftes")
def ftes() -> list[dict]:
    s = _settings()
    reg = FTERegistry.discover(s)
    icons = _available_icons()
    folders = [f.folder_name for f in reg.all()]
    assigned = assign_icons(folders, icons)  # stable defaults, persisted once
    out = []
    for fte in reg.all():
        state = fte.persisted_state()
        icon_file = assigned.get(fte.folder_name)
        mp = fte.manifest.prompt
        prof = s.guardrail_profiles[fte.guardrail_profile]
        out.append(
            {
                "folder": fte.folder_name,
                "role": fte.role,
                "icon": fte.icon,  # emoji fallback
                "icon_url": (f"/icons/{icon_file}" if icon_file else None),
                "icon_file": icon_file,
                "intent": fte.intent,
                "guardrail_profile": fte.guardrail_profile,
                "tools": fte.manifest.tools.allow,
                "callable_by_peers": fte.manifest.collaboration.callable_by_peers,
                "may_call": fte.manifest.collaboration.may_call,
                "backend": (f"{state.backend}:{state.model}" if state else None),
                # FTE-owned prompt declarations (what the agent asked for).
                "prompt": {
                    "role": (mp.role.name if mp.role else fte.role),
                    "template": fte.manifest.context.system_prompt,
                    "protected_instructions": [i.id for i in mp.protected_instructions],
                    "requested_context": mp.context.request,
                    "permitted_context": prof.prompt.permitted_context,
                    "rewriting": {
                        "enabled": mp.rewriting.enabled,
                        "allowed_operations": mp.rewriting.allowed_operations,
                    },
                },
            }
        )
    return out


def _write_agent_prompt_block(agent_yaml: Path, prompt_dict: dict) -> None:
    """Rewrite ONLY the top-level ``prompt:`` block of an agent.yaml in place.

    Preserves every other line (including comments) by splicing: the existing
    prompt block is removed and a freshly-dumped one appended. The prompt block is
    machine-managed from the UI, so it does not need inline comments.
    """
    import re

    import yaml as _yaml

    text = agent_yaml.read_text(encoding="utf-8")
    lines = text.splitlines()
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        if re.match(r"^prompt:\s*$", lines[i]) or re.match(r"^prompt:\s+\S", lines[i]):
            i += 1  # drop the block body: blank or indented lines until the next col-0 key
            while i < n and (lines[i].strip() == "" or lines[i][:1] in (" ", "\t")):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    body = _yaml.safe_dump(
        {"prompt": prompt_dict}, sort_keys=False, default_flow_style=False
    ).rstrip()
    new_text = "\n".join(out).rstrip() + "\n\n" + body + "\n"
    agent_yaml.write_text(new_text, encoding="utf-8")


def _prompt_view(fte, s) -> dict:
    mp = fte.manifest.prompt
    prof = s.guardrail_profiles[fte.guardrail_profile]
    pol = s.effective_prompt_policy(prof)
    return {
        "folder": fte.folder_name,
        "role": fte.role,
        "editable": (fte.folder / "agent.yaml").exists(),
        # agent-defined (editable):
        "prompt": {
            "role": ({"name": mp.role.name, "purpose": mp.role.purpose} if mp.role else None),
            "protected_instructions": [
                {"id": i.id, "text": i.text} for i in mp.protected_instructions
            ],
            "context": {"request": mp.context.request},
            "rewriting": {
                "enabled": mp.rewriting.enabled,
                "allowed_operations": mp.rewriting.allowed_operations,
            },
        },
        # fortress-granted bounds the agent config must stay within:
        "permitted_context": prof.prompt.permitted_context,
        "allowed_rewrite_operations": pol.allowed_rewrite_operations,
        "max_protected_instructions": pol.max_protected_instructions,
        # harness-enforced controls (read-only; the agent can never weaken these):
        "fortress_controls": {
            name: {"enabled": c.enabled, "action": c.action, "mandatory": c.mandatory}
            for name, c in pol.controls().items()
        },
        "guardrail_profile": fte.guardrail_profile,
    }


@app.get("/api/ftes/{folder}/prompt")
def get_agent_prompt(folder: str) -> dict:
    """The agent's prompt guardrails + the Fortress bounds they must stay within."""
    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    return _prompt_view(fte, s)


class AgentPromptRequest(BaseModel):
    role: dict | None = None
    protected_instructions: list[dict] = []
    context: dict = {}
    rewriting: dict = {}


@app.put("/api/ftes/{folder}/prompt")
def set_agent_prompt(folder: str, req: AgentPromptRequest) -> dict:
    """Define agent-level prompt guardrails. Validated against the Fortress policy:
    a config that contradicts/weakens the harness policy is REJECTED with a reason."""
    from pydantic import ValidationError

    from harness.fte.prompt_config import PromptConfig
    from harness.guardrails.prompt.firewall import PromptFirewall

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    agent_yaml = fte.folder / "agent.yaml"
    if not agent_yaml.exists():
        raise HTTPException(status_code=400, detail="this FTE has no editable agent.yaml")

    prompt_dict = {k: v for k, v in req.model_dump().items() if v not in (None, [], {})}
    # 1. schema validation (unknown fields rejected; the agent cannot express a
    #    Fortress-control toggle - there is no such field).
    try:
        candidate = PromptConfig.model_validate(prompt_dict)
    except ValidationError as exc:
        return {"ok": False, "error": f"invalid agent prompt config:\n{exc}", "violations": []}

    # 2. policy validation (must not contradict the harness policy).
    prof = s.guardrail_profiles[fte.guardrail_profile]
    pol = s.effective_prompt_policy(prof)
    fw = PromptFirewall(
        pol, prof, fte.role, candidate, permitted_context=prof.prompt.permitted_context
    )
    try:
        template_text = fte.system_prompt_text()
    except Exception:  # noqa: BLE001
        template_text = ""
    decision = fw.evaluate_build(template_text, template_text)
    if not decision.allowed:
        return {
            "ok": False,
            "error": decision.reason,
            "violations": [
                {"control": v.name, "reason": v.reason, "event": v.event}
                for v in decision.violations
            ],
        }

    # 3. persist to the portable agent.yaml (prompt block only).
    _write_agent_prompt_block(agent_yaml, prompt_dict)
    return {"ok": True, "folder": folder, "prompt": prompt_dict}


@app.get("/api/prompt-security")
def prompt_security() -> dict:
    """Fortress-enforced prompt-security controls (read-only; admin-controlled)."""
    p = _settings().prompt_security
    return {
        "version": p.version,
        "enabled": p.enabled,
        "fail_closed": p.fail_closed,
        "controls": {
            name: {"enabled": c.enabled, "action": c.action, "mandatory": c.mandatory}
            for name, c in p.controls().items()
        },
        "limits": {
            "max_template_chars": p.max_template_chars,
            "max_protected_instructions": p.max_protected_instructions,
        },
        "allowed_rewrite_operations": p.allowed_rewrite_operations,
        "redact_prompts_in_audit": p.redact_prompts_in_audit,
    }


@app.get("/api/icons")
def icons() -> list[dict]:
    """The icon library available for agents."""
    return [{"file": name, "url": f"/icons/{name}"} for name in _available_icons()]


class IconRequest(BaseModel):
    icon: str


@app.post("/api/ftes/{folder}/icon")
def set_icon(folder: str, req: IconRequest) -> dict:
    """Change an agent's icon (persisted to .harness/fte_icons.json)."""
    available = _available_icons()
    if req.icon not in available:
        raise HTTPException(status_code=400, detail=f"unknown icon '{req.icon}'")
    reg = FTERegistry.discover(_settings())
    if folder not in {f.folder_name for f in reg.all()}:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    _save_icon_override(folder, req.icon)
    return {"folder": folder, "icon_file": req.icon, "icon_url": f"/icons/{req.icon}"}


@app.get("/api/guardrails")
def guardrails() -> list[dict]:
    s = _settings()
    return [p.model_dump() for p in s.guardrail_profiles.values()]


@app.get("/api/matrix")
def matrix() -> dict:
    return _settings().matrix.allowed


@app.get("/api/audit")
def audit(limit: int = 100) -> list[dict]:
    return AuditLedger().read(limit=limit)


@app.get("/api/findings/{engagement}")
def findings(engagement: str) -> list[dict]:
    path = ENGAGEMENTS_DIR / engagement / ".memory" / "findings.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


@app.get("/api/report/{engagement}")
def report(engagement: str) -> dict:
    path = ENGAGEMENTS_DIR / engagement / "report.md"
    if not path.exists():
        raise HTTPException(status_code=404, detail="no report for this engagement")
    return {"engagement": engagement, "markdown": path.read_text(encoding="utf-8")}


@app.get("/api/traces")
def traces() -> list[str]:
    d = _settings().harness.observability.trace_dir
    tdir = (REPO_ROOT / d) if not Path(d).is_absolute() else Path(d)
    if not tdir.exists():
        return []
    return sorted(p.stem for p in tdir.glob("*.json"))


@app.get("/api/evals")
def evals() -> list[dict]:
    from harness.observability.evals import default_cases, run_evals

    return [
        {"name": r.name, "passed": r.passed, "detail": r.detail} for r in run_evals(default_cases())
    ]


# --------------------------------------------------------------------------- #
# Action endpoints (server-side enforcement)
# --------------------------------------------------------------------------- #


class ScopeRequest(BaseModel):
    target: str
    scopes: list[str] = ["target:read", "scan:active"]
    approved_by: str = "operator"
    note: str = ""


@app.get("/api/scope")
def scope_list() -> list[dict]:
    from harness.environment.scope import ScopeStore

    return [a.__dict__ for a in ScopeStore().list()]


@app.post("/api/scope")
def scope_authorize(req: ScopeRequest) -> dict:
    from harness.environment.scope import ScopeStore

    auth = ScopeStore().authorize(req.target, req.scopes, req.approved_by, req.note)
    return auth.__dict__


class ValidateRequest(BaseModel):
    yaml: str


@app.post("/api/ftes/validate")
def validate_manifest(req: ValidateRequest) -> dict:
    """Validate an uploaded agent.yaml against the schema (agent-import preflight)."""
    import tempfile

    import yaml as _yaml

    from harness.fte.manifest import load_manifest

    try:
        data = _yaml.safe_load(req.yaml)
        if not isinstance(data, dict):
            return {"ok": False, "errors": ["top level must be a mapping"]}
    except _yaml.YAMLError as exc:
        return {"ok": False, "errors": [f"invalid YAML: {exc}"]}

    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "agent.yaml").write_text(req.yaml, encoding="utf-8")
        (d / "system_prompt.md").write_text("# placeholder\n", encoding="utf-8")
        try:
            m = load_manifest(d)
        except ManifestError as exc:
            return {"ok": False, "errors": [str(exc)]}

    s = _settings()
    warnings = []
    if m.guardrails.profile not in s.guardrail_profiles:
        warnings.append(f"guardrail profile '{m.guardrails.profile}' not defined in this fortress")
    if m.backend.suggested not in s.harness.backends:
        warnings.append(f"suggested backend '{m.backend.suggested}' not in this fortress catalog")
    return {"ok": True, "role": m.identity.role, "warnings": warnings}


class RunRequest(BaseModel):
    fte: str
    task: str
    engagement: str = "default"


@app.post("/api/session/run")
def session_run(req: RunRequest) -> dict:
    """Run one task to completion and return the transcript (server-side guarded)."""
    result, observer = _run_session(req)
    return {
        "final": result.final,
        "steps": result.steps,
        "stopped_reason": result.stopped_reason,
        "tool_calls": [
            {"tool": c.tool, "allowed": c.allowed, "observation": c.observation}
            for c in result.tool_calls
        ],
        "metrics": observer.summary() if observer else {},
    }


@app.post("/api/session/stream")
def session_stream(req: RunRequest) -> StreamingResponse:
    """Stream the think->act->observe loop live over SSE."""
    runnable = _build_runnable(req)

    def gen():
        for event in runnable.agent.run_iter(req.task):
            payload = {k: v for k, v in event.items() if k != "record"}
            yield f"data: {json.dumps(payload)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


def _build_runnable(req: RunRequest):
    from harness.fte.manager import MANAGER_ROLE, roster_markdown
    from harness.llm import build_client
    from harness.observability import AuditLedger as _AL
    from harness.observability import SessionObserver
    from harness.runtime import build_agent, build_broker

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = reg.by_role(req.fte) or next((f for f in reg.all() if f.folder_name == req.fte), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE '{req.fte}'")
    backend_name, model = fte.resolve_backend(s)
    client = build_client(s.harness, backend_name, model)
    ws = ENGAGEMENTS_DIR / req.engagement
    ws.mkdir(parents=True, exist_ok=True)
    ledger = _AL()
    observer = SessionObserver(ledger=ledger, actor=fte.role)

    # Every session gets a broker so an agent can activate peers (the Manager
    # especially). The Manager also receives the live team roster in its context.
    def llm_for(role: str):
        f = reg.by_role(role)
        bn, mdl = f.resolve_backend(s) if f else (backend_name, model)
        return build_client(s.harness, bn, mdl)

    broker = build_broker(s, reg, llm_for, workspace=ws, ledger=ledger)
    roster = roster_markdown(reg.all()) if fte.role == MANAGER_ROLE else None
    return build_agent(
        fte, client, s, workspace=ws, ledger=ledger, observer=observer, broker=broker, roster=roster
    )


def _run_session(req: RunRequest):
    runnable = _build_runnable(req)
    result = runnable.run(req.task)
    return result, runnable.observer


# --------------------------------------------------------------------------- #
# Static UI: prefer a built React SPA (web/dist), else the bundled dashboard.
# --------------------------------------------------------------------------- #

if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="spa")
elif STATIC_DIR.exists():

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(str(STATIC_DIR / "index.html"))

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
