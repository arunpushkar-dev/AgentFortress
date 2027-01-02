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
import os
import tempfile as _tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from harness.config import REPO_ROOT, load_settings
from harness.fte import FTERegistry
from harness.fte.manifest import ManifestError
from harness.observability.audit import AuditLedger
from harness.onboarding import paths as _ob_paths
from harness.onboarding.archive import ArchiveSecurityError
from harness.onboarding.controller import ImportController, ImportError_
from harness.onboarding.models import SourceType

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
                # FTE-owned output contract (additive; the Fortress enforces release).
                "output_contract": {
                    "expected_format": fte.manifest.output_contract.expected_format,
                    "required_fields": fte.manifest.output_contract.required_fields,
                    "forbidden_fields": fte.manifest.output_contract.forbidden_fields,
                    "citations_expected": fte.manifest.output_contract.citations_expected,
                    "categories": fte.manifest.output_contract.categories,
                    "data_classification": fte.manifest.output_contract.data_classification,
                },
            }
        )
    return out


def _write_agent_block(agent_yaml: Path, key: str, block_dict: dict) -> None:
    """Rewrite ONLY the top-level ``<key>:`` block of an agent.yaml in place.

    Preserves every other line (including comments) by splicing: the existing
    block is removed and a freshly-dumped one appended. These blocks are
    machine-managed from the UI, so they do not need inline comments.
    """
    import re

    import yaml as _yaml

    text = agent_yaml.read_text(encoding="utf-8")
    lines = text.splitlines()
    pat = re.compile(rf"^{re.escape(key)}:\s*(\S.*)?$")
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        if pat.match(lines[i]):
            i += 1  # drop the block body: blank or indented lines until the next col-0 key
            while i < n and (lines[i].strip() == "" or lines[i][:1] in (" ", "\t")):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    body = _yaml.safe_dump({key: block_dict}, sort_keys=False, default_flow_style=False).rstrip()
    new_text = "\n".join(out).rstrip() + "\n\n" + body + "\n"
    agent_yaml.write_text(new_text, encoding="utf-8")


def _write_agent_prompt_block(agent_yaml: Path, prompt_dict: dict) -> None:
    """Rewrite ONLY the top-level ``prompt:`` block of an agent.yaml in place."""
    _write_agent_block(agent_yaml, "prompt", prompt_dict)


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


@app.get("/api/ftes/{folder}/system-prompt")
def get_agent_system_prompt(folder: str) -> dict:
    """The raw system-prompt template text for this FTE (e.g. the Manager)."""
    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    rel = fte.manifest.context.system_prompt
    try:
        text = fte.system_prompt_text()
    except Exception:  # noqa: BLE001 — synthesised FTEs may have no file on disk
        text = ""
    # editable only when the template file lives in a real, writable FTE folder.
    editable = bool(fte.folder) and (fte.folder / "agent.yaml").exists()
    return {
        "folder": folder,
        "role": fte.role,
        "path": rel,
        "text": text,
        "editable": editable,
        "max_chars": s.prompt_security.max_template_chars,
    }


class SystemPromptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


@app.put("/api/ftes/{folder}/system-prompt")
def set_agent_system_prompt(folder: str, req: SystemPromptRequest) -> dict:
    """Overwrite an FTE's system-prompt template file.

    The new text is validated through the Prompt Firewall build phase (same policy
    every model call is governed by); if it would be rejected at build time we save
    nothing and return the violations, so a broken prompt never reaches the agent.
    """
    from harness.guardrails.prompt.firewall import PromptFirewall

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    if not (fte.folder / "agent.yaml").exists():
        raise HTTPException(status_code=400, detail="this FTE has no editable folder on disk")

    text = req.text
    limit = s.prompt_security.max_template_chars
    if len(text) > limit:
        return {"ok": False, "error": f"system prompt exceeds the {limit}-char limit"}

    # Validate against the Fortress prompt policy BEFORE persisting (fail-closed).
    prof = s.guardrail_profiles[fte.guardrail_profile]
    pol = s.effective_prompt_policy(prof)
    fw = PromptFirewall(
        pol,
        prof,
        fte.role,
        fte.manifest.prompt,
        permitted_context=prof.prompt.permitted_context,
    )
    decision = fw.evaluate_build(text, text)
    if not decision.allowed:
        return {
            "ok": False,
            "error": decision.reason,
            "violations": [
                {"control": v.name, "reason": v.reason, "event": v.event}
                for v in decision.violations
            ],
        }

    path = fte.folder / fte.manifest.context.system_prompt
    path.write_text(text, encoding="utf-8")
    return {"ok": True, "folder": folder, "path": fte.manifest.context.system_prompt}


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


def _output_ctrl_view(c) -> dict:
    # safety_disclaimer has no `action`; every other output control does.
    return {
        "enabled": c.enabled,
        "action": getattr(c, "action", "—"),
        "mandatory": getattr(c, "mandatory", True),
    }


def _output_view(fte, s) -> dict:
    oc = fte.manifest.output_contract
    prof = s.guardrail_profiles[fte.guardrail_profile]
    pol = s.effective_output_policy(prof)
    return {
        "folder": fte.folder_name,
        "role": fte.role,
        "editable": (fte.folder / "agent.yaml").exists(),
        # agent-defined (editable) — additive only; cannot weaken a Fortress control:
        "output_contract": {
            "expected_format": oc.expected_format,
            "expected_schema": oc.expected_schema,
            "required_fields": oc.required_fields,
            "forbidden_fields": oc.forbidden_fields,
            "citations_expected": oc.citations_expected,
            "categories": oc.categories,
            "data_classification": oc.data_classification,
        },
        # choices to populate the editor:
        "formats": ["text", "markdown", "json", "html", "code", "structured"],
        "classifications": [
            "PUBLIC",
            "INTERNAL",
            "CONFIDENTIAL",
            "RESTRICTED",
            "PII",
            "PCI",
            "SECRET",
        ],
        "disclaimer_categories": [r.category for r in pol.safety_disclaimer.rules],
        # harness-enforced controls (read-only; the agent can never weaken these):
        "fortress_controls": {name: _output_ctrl_view(c) for name, c in pol.controls().items()},
        "guardrail_profile": fte.guardrail_profile,
    }


@app.get("/api/ftes/{folder}/output-contract")
def get_agent_output(folder: str) -> dict:
    """The agent's output contract + the Fortress output controls that govern it."""
    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    return _output_view(fte, s)


class AgentOutputContractRequest(BaseModel):
    # Forbid unknown fields at the boundary: the agent level is additive only, so a
    # body carrying a Fortress-control key (e.g. secret_detection) is a 422, never a
    # silent no-op. The two levels stay segregated and cannot be conflated.
    model_config = ConfigDict(extra="forbid")

    expected_format: str | None = None
    expected_schema: dict | None = None
    required_fields: list[str] = []
    forbidden_fields: list[str] = []
    citations_expected: bool = False
    categories: list[str] = []
    data_classification: str | None = None


@app.put("/api/ftes/{folder}/output-contract")
def set_agent_output(folder: str, req: AgentOutputContractRequest) -> dict:
    """Define an agent's output contract. It is *additive*: it can only add
    constraints the Fortress validates, never disable or weaken a control (there
    is no field to do so). Schema-validated; unknown fields are rejected."""
    from pydantic import ValidationError

    from harness.fte.output_contract import OutputContract

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    agent_yaml = fte.folder / "agent.yaml"
    if not agent_yaml.exists():
        raise HTTPException(status_code=400, detail="this FTE has no editable agent.yaml")

    # Keep only meaningful (non-default) values so the persisted block stays minimal.
    oc_dict = {k: v for k, v in req.model_dump().items() if v not in (None, [], {}, False)}
    # 1. schema validation (unknown fields rejected; there is no field by which an
    #    agent could toggle a Fortress control, so the schema itself enforces that
    #    the agent level can only ADD constraints, never weaken the Fortress level).
    try:
        candidate = OutputContract.model_validate(oc_dict)
    except ValidationError as exc:
        return {"ok": False, "error": f"invalid output contract:\n{exc}", "violations": []}

    # 2. non-contradiction validation: the agent level must not contradict itself
    #    or the Fortress level.
    prof = s.guardrail_profiles[fte.guardrail_profile]
    pol = s.effective_output_policy(prof)
    violations = _output_contract_contradictions(candidate, pol)
    if violations:
        return {
            "ok": False,
            "error": "output contract contradicts policy / itself",
            "violations": violations,
        }

    # 3. persist to the portable agent.yaml (output_contract block only).
    _write_agent_block(agent_yaml, "output_contract", oc_dict)
    return {"ok": True, "folder": folder, "output_contract": oc_dict}


def _output_contract_contradictions(oc, pol) -> list[dict]:
    """Return any ways an agent output contract would contradict itself or the
    Fortress policy. The agent level may only ADD to the Fortress level; anything
    that pulls against it is rejected so the two levels can never disagree."""
    v: list[dict] = []
    # (a) self-contradiction: a field cannot be both required and forbidden.
    both = sorted(set(oc.required_fields) & set(oc.forbidden_fields))
    if both:
        v.append(
            {
                "control": "schema",
                "reason": f"field(s) both required and forbidden: {', '.join(both)}",
            }
        )
    # (b) structured-field constraints require a structured format to apply to.
    if (
        oc.required_fields or oc.forbidden_fields or oc.expected_schema
    ) and oc.expected_format not in (
        None,
        "json",
        "structured",
    ):
        v.append(
            {
                "control": "format_enforcement",
                "reason": f"schema/field constraints need expected_format json|structured, not '{oc.expected_format}'",
            }
        )
    # (c) the agent may ask for MORE than the Fortress enforces, but if it declares a
    #     constraint the Fortress has switched OFF, warn that the Fortress floor wins
    #     (it is not enforced) — surfaced so the two levels never silently disagree.
    if oc.citations_expected and not pol.citations.enabled:
        v.append(
            {
                "control": "citations",
                "reason": "contract expects citations but the Fortress citations control is disabled; "
                "enable it at the Fortress/profile level or the contract is not enforced",
            }
        )
    return v


@app.get("/api/output-security")
def output_security() -> dict:
    """Fortress-enforced output-security controls (read-only; admin-controlled)."""
    p = _settings().output_security
    return {
        "version": p.version,
        "enabled": p.enabled,
        "fail_closed": p.fail_closed,
        "controls": {name: _output_ctrl_view(c) for name, c in p.controls().items()},
        "pii_data_types": p.pii_masking.data_types,
        "channels": sorted(p.channels.keys()),
        "a2a_require_same_session": p.a2a_require_same_session,
        "redact_values_in_audit": p.redact_values_in_audit,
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


def _scrub_matrix_role(role: str, path: Path | None = None) -> list[str]:
    """Remove an agent's role from settings/interaction_matrix.yaml, end to end:
    drop its caller entry line and strip it from every other caller's callee list.
    Line-based so the file's comments/layout survive. Returns what changed."""
    import re

    path = path or (REPO_ROOT / "settings" / "interaction_matrix.yaml")
    if not path.exists():
        return []
    r = re.escape(role)
    changed: list[str] = []
    out: list[str] = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        # a caller entry line "<role>:" at column 0 — drop the whole (single-line) entry
        key = re.match(r"^(['\"]?)(.+?)\1\s*:", ln)
        if key and key.group(2) == role and ln[:1] not in (" ", "\t", "#"):
            changed.append(f"matrix: removed caller '{role}'")
            continue
        # strip "<role>" from any inline [ ... ] callee list
        if "[" in ln and re.search(rf"['\"]\s*{r}\s*['\"]", ln):
            new = re.sub(rf"['\"]\s*{r}\s*['\"]\s*,\s*", "", ln)
            new = re.sub(rf",\s*['\"]\s*{r}\s*['\"]", "", new)
            new = re.sub(rf"['\"]\s*{r}\s*['\"]", "", new)
            if new != ln:
                changed.append(f"matrix: removed callee '{role}' from a list")
                ln = new
        out.append(ln)
    if changed:
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return changed


@app.delete("/api/ftes/{folder}")
def delete_fte(folder: str) -> dict:
    """Delete an agent from the fortress end to end — no code, artifacts or entries
    left behind: the portable ``ftes/<folder>/`` tree, its persisted runtime state,
    its icon assignment, and its interaction-matrix references. Audit-logged.

    The built-in Manager cannot be deleted (it is synthesized and would reappear).
    """
    import shutil

    from harness.fte.manager import MANAGER_ROLE
    from harness.fte.state import state_dir

    reg = FTERegistry.discover(_settings())
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    if fte.role == MANAGER_ROLE:
        raise HTTPException(status_code=400, detail="the built-in Manager cannot be deleted")
    if not fte.folder.exists():
        raise HTTPException(status_code=400, detail="this agent has no on-disk folder to delete")

    removed: list[str] = []
    # 1) the portable agent folder (code / prompt / tools / knowledge)
    shutil.rmtree(fte.folder)
    removed.append(str(fte.folder.relative_to(REPO_ROOT)).replace("\\", "/"))
    # ...and any now-empty parent dirs up to (but not including) ftes/
    parent = fte.folder.parent
    ftes_root = REPO_ROOT / "ftes"
    while parent != ftes_root and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent
    # 2) persisted runtime state (.harness/fte_state/<folder>.json)
    state_file = state_dir() / f"{folder}.json"
    if state_file.exists():
        state_file.unlink()
        removed.append(f".harness/fte_state/{folder}.json")
    # 3) icon assignment (.harness/fte_icons.json)
    icon_map = _icon_map()
    if folder in icon_map:
        del icon_map[folder]
        _save_icon_map(icon_map)
        removed.append(f"icon assignment for '{folder}'")
    # 4) interaction-matrix references (by role)
    removed += _scrub_matrix_role(fte.role)
    # 5) any saved conversation memory for this agent (nothing of it remains)
    for k in [k for k in CONVERSATIONS if k[1] == fte.role]:
        del CONVERSATIONS[k]
        removed.append(f"conversation memory for '{fte.role}'")

    AuditLedger().append(
        {
            "type": "fte_deleted",
            "actor": "operator",
            "folder": folder,
            "role": fte.role,
            "removed": removed,
        }
    )
    return {"ok": True, "folder": folder, "role": fte.role, "removed": removed}


# --------------------------------------------------------------------------- #
# Per-agent model configuration: pick ANY provider + model for each agent
# (catalog backend or a custom OpenAI-compatible endpoint), editable anytime.
# A secret VALUE is written only to .env (gitignored) under its env-var NAME and
# never stored in the agent's portable state or returned by the API.
# --------------------------------------------------------------------------- #
def _backend_catalog(s) -> list[dict]:
    out = []
    for name, be in s.harness.backends.items():
        out.append(
            {
                "name": name,
                "label": be.label,
                "default_model": be.default_model,
                "base_url": be.base_url,
                "api_key_env": be.api_key_env,
                "requires_key": be.api_key_env is not None,
                "key_present": be.key_present(),
                "models": be.models,
            }
        )
    return out


def _backend_view(fte, s) -> dict:
    state = fte.persisted_state()
    is_custom = bool(state and state.backend == "custom")
    if is_custom:
        name, model = "custom", state.model
        key_env, base_url, label = state.api_key_env, state.base_url, state.label or "Custom"
        key_present = key_env is None or bool(os.environ.get(key_env))
    else:
        name, model = fte.resolve_backend(s)
        be = s.harness.backends.get(name)
        key_env = be.api_key_env if be else None
        base_url = be.base_url if be else None
        label = be.label if be else name
        key_present = be.key_present() if be else False
    return {
        "folder": fte.folder_name,
        "role": fte.role,
        "configured": state is not None,
        "suggested": fte.manifest.backend.suggested,
        "current": {
            "backend": name,
            "model": model,
            "label": label,
            "base_url": base_url,
            "api_key_env": key_env,
            "key_present": key_present,
        },
        "catalog": _backend_catalog(s),
    }


def _set_env_key(name: str, value: str) -> None:
    """Write/replace KEY=VALUE in .env (gitignored) and apply it to the live process.

    The value never enters the agent state, the repo (beyond .env), logs, or an API
    response. Applying it to os.environ means the change takes effect without a
    restart.
    """
    import re as _re

    env_path = REPO_ROOT / ".env"
    lines, found = [], False
    if env_path.exists():
        for ln in env_path.read_text(encoding="utf-8").splitlines():
            if _re.match(rf"^\s*{_re.escape(name)}\s*=", ln):
                lines.append(f"{name}={value}")
                found = True
            else:
                lines.append(ln)
    if not found:
        lines.append(f"{name}={value}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ[name] = value


@app.get("/api/ftes/{folder}/backend")
def get_agent_backend(folder: str) -> dict:
    """The agent's current model config + the backend catalog it can pick from."""
    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    return _backend_view(fte, s)


class BackendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backend: str  # a catalog name, or "custom"
    model: str
    base_url: str | None = None  # custom only
    api_key_env: str | None = None  # custom only (name of the env var)
    label: str | None = None  # custom only
    api_key: str | None = None  # optional; written to .env, never stored


def _build_model_state(req: BackendRequest, s):
    """Validate a model-config request → (FTEState | None, error | None).

    Shared by the per-agent config and the Fortress system-model config. An optional
    API key is written to .env only (never persisted in state or returned).
    """
    from harness.fte.state import FTEState

    model = (req.model or "").strip()
    if not model:
        return None, "a model is required"

    if req.backend == "custom":
        base_url = (req.base_url or "").strip()
        if not base_url:
            return None, "a custom backend requires a base_url (OpenAI-compatible)"
        api_key_env = (req.api_key_env or "").strip() or None
        label = (req.label or "Custom").strip()
    else:
        if req.backend not in s.harness.backends:
            known = ", ".join(s.harness.backends)
            return None, f"unknown backend '{req.backend}' (choose one of: {known}, or 'custom')"
        be = s.harness.backend(req.backend)
        base_url, api_key_env, label = None, be.api_key_env, None

    if req.api_key:
        if api_key_env is None:
            return None, "this backend is keyless (e.g. Ollama) — no API key needed"
        _set_env_key(api_key_env, req.api_key)

    return (
        FTEState(
            backend=req.backend,
            model=model,
            base_url=base_url,
            api_key_env=api_key_env,
            label=(label if req.backend == "custom" else None),
        ),
        None,
    )


@app.put("/api/ftes/{folder}/backend")
def set_agent_backend(folder: str, req: BackendRequest) -> dict:
    """Configure which LLM backend + model this agent uses. Editable anytime."""
    from harness.fte.state import save_fte_state

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")

    state, error = _build_model_state(req, s)
    if error:
        return {"ok": False, "error": error}
    save_fte_state(folder, state)
    AuditLedger().append(
        {
            "type": "fte_backend_configured",
            "actor": "operator",
            "folder": folder,
            "role": fte.role,
            "backend": req.backend,
            "model": state.model,
            "key_captured": bool(req.api_key),  # fact only — never the value
        }
    )
    return {"ok": True, **_backend_view(fte, s)}


@app.delete("/api/ftes/{folder}/backend")
def clear_agent_backend(folder: str) -> dict:
    """Clear the agent's model config (revert to the manifest's suggested backend)."""
    from harness.fte.state import state_dir

    reg = FTERegistry.discover(_settings())
    if folder not in {f.folder_name for f in reg.all()}:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    sf = state_dir() / f"{folder}.json"
    if sf.exists():
        sf.unlink()
    return {"ok": True, "folder": folder}


@app.post("/api/ftes/{folder}/backend/test")
def test_agent_backend(folder: str) -> dict:
    """Live reachability check: build the agent's client and send one tiny prompt."""
    from harness.llm import Message, build_client_from_config

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = next((f for f in reg.all() if f.folder_name == folder), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    try:
        cfg, model = fte.resolve_backend_config(s)
        client = build_client_from_config(cfg, model)
        resp = client.chat([Message("user", "Reply with the word: ok")])
        return {"ok": True, "model": model, "sample": (resp.content or "")[:120]}
    except Exception as exc:  # noqa: BLE001 — surface a friendly reachability error
        return {"ok": False, "error": _friendly_llm_error(exc)}


class BackendProbeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backend: str
    base_url: str | None = None
    api_key_env: str | None = None
    api_key: str | None = None  # used for the probe only; not stored


def _friendly_llm_error(exc: Exception, context: str = "chat") -> str:
    """Turn a raw provider/SDK error into a short, human message (no raw JSON dumps).

    ``context`` is "models" for the model-list probe or "chat" for a completion/test,
    so a 404 reads correctly in each case (missing /models vs. unknown model id).
    """
    msg = str(exc)
    low = msg.lower()
    if "401" in msg or "invalid_api_key" in low or "incorrect api key" in low or "unauthor" in low:
        return "the API key is missing or invalid for this provider — add a valid key and try again"
    if "403" in msg or "permission" in low or "forbidden" in low:
        return "the API key lacks permission for this provider"
    if "connection" in low or "connect" in low or "timed out" in low or "getaddrinfo" in low:
        return "could not reach the provider endpoint (check the base URL / network)"
    model_bad = (
        "no endpoints found" in low
        or "not a valid model" in low
        or "unknown model" in low
        or (
            "model" in low
            and ("not found" in low or "not exist" in low or "invalid" in low or "no such" in low)
        )
    )
    _model_hint = (
        "this model id can’t be used for chat here — it may be listed but not "
        "chat-capable, deprecated, or not enabled for your key. Pick a standard chat "
        "model (e.g. gpt-4o-mini, gpt-5-mini, gpt-5-chat-latest) and click Test connection."
    )
    if model_bad:
        return _model_hint
    if "404" in msg or "not found" in low:
        if context == "models":
            return "this provider does not expose a model list at that endpoint — type the model name instead"
        return _model_hint
    return msg.split("\n")[0][:160]


def _probe_models(req: BackendProbeRequest, s) -> dict:
    """Shared live ``GET /models`` probe for both agents and the Fortress model."""
    extra_headers: dict = {}
    if req.backend == "custom":
        base_url, api_key_env = (req.base_url or None), (req.api_key_env or None)
        if not base_url:
            return {"ok": False, "error": "enter the endpoint base URL first"}
    else:
        if req.backend not in s.harness.backends:
            return {"ok": False, "error": f"unknown backend '{req.backend}'"}
        be = s.harness.backend(req.backend)
        base_url, api_key_env, extra_headers = be.base_url, be.api_key_env, be.extra_headers

    # A key-requiring provider needs a real key BEFORE we call it — otherwise we'd
    # send a dummy key and get a confusing 401. Ask for the key instead.
    key = req.api_key or (os.environ.get(api_key_env) if api_key_env else None)
    if api_key_env and not key:
        return {
            "ok": False,
            "error": f"enter the provider’s API key first, then fetch (needs {api_key_env})",
        }
    try:
        from openai import OpenAI

        client = OpenAI(
            base_url=base_url, api_key=key or "not-needed", default_headers=extra_headers or None
        )
        data = client.models.list()
        ids = sorted({m.id for m in getattr(data, "data", [])})
        if not ids:
            return {
                "ok": False,
                "error": "provider returned no models — type the model name instead",
            }
        return {"ok": True, "models": ids}
    except Exception as exc:  # noqa: BLE001 — friendly error; keep static suggestions
        return {"ok": False, "error": _friendly_llm_error(exc, "models")}


@app.post("/api/ftes/{folder}/backend/models")
def list_backend_models(folder: str, req: BackendProbeRequest) -> dict:
    """Fetch the provider's LIVE model list (OpenAI-compatible ``GET /models``).

    Lets the operator pick the latest model a provider offers without us hardcoding
    it. Model discovery is a harness-level administrative task, so it requires the
    Fortress system model to be configured first; the per-agent fetch is gated on it.
    """
    from harness.fortress_model import is_configured

    s = _settings()
    reg = FTERegistry.discover(s)
    if folder not in {f.folder_name for f in reg.all()}:
        raise HTTPException(status_code=404, detail=f"no FTE folder '{folder}'")
    if not is_configured():
        return {
            "ok": False,
            "needs_fortress_model": True,
            "error": "Model discovery is a harness-level task. Configure the Fortress "
            "system model first (Fortress → System Model), then fetch.",
        }
    return _probe_models(req, s)


# --------------------------------------------------------------------------- #
# The Fortress system model: a DEDICATED model for harness-level admin/security
# tasks. Stored separately (.harness/fortress_model.json), never shared with or
# inherited by any agent (not even the Manager). Unconfigured => clear error.
# --------------------------------------------------------------------------- #
def _fortress_model_view(s) -> dict:
    from harness.fortress_model import load_fortress_model

    state = load_fortress_model()
    if state is None:
        return {"configured": False, "current": None, "catalog": _backend_catalog(s)}
    if state.backend == "custom":
        name, key_env, base_url, label = (
            "custom",
            state.api_key_env,
            state.base_url,
            (state.label or "Custom"),
        )
        key_present = key_env is None or bool(os.environ.get(key_env))
    else:
        be = s.harness.backends.get(state.backend)
        name = state.backend
        key_env = be.api_key_env if be else None
        base_url = be.base_url if be else None
        label = be.label if be else state.backend
        key_present = be.key_present() if be else False
    return {
        "configured": True,
        "current": {
            "backend": name,
            "model": state.model,
            "label": label,
            "base_url": base_url,
            "api_key_env": key_env,
            "key_present": key_present,
        },
        "catalog": _backend_catalog(s),
    }


@app.get("/api/fortress/model")
def get_fortress_model() -> dict:
    return _fortress_model_view(_settings())


@app.put("/api/fortress/model")
def set_fortress_model(req: BackendRequest) -> dict:
    """Configure the Fortress system model (dedicated to the harness). Editable anytime."""
    from harness.fortress_model import save_fortress_model

    s = _settings()
    state, error = _build_model_state(req, s)
    if error:
        return {"ok": False, "error": error}
    save_fortress_model(state)
    AuditLedger().append(
        {
            "type": "fortress_model_configured",
            "actor": "operator",
            "backend": req.backend,
            "model": state.model,
            "key_captured": bool(req.api_key),
        }
    )
    return {"ok": True, **_fortress_model_view(s)}


@app.delete("/api/fortress/model")
def clear_fortress_model_ep() -> dict:
    from harness.fortress_model import clear_fortress_model

    clear_fortress_model()
    return {"ok": True}


@app.post("/api/fortress/model/test")
def test_fortress_model() -> dict:
    from harness.fortress_model import FortressModelError, resolve_fortress_backend_config
    from harness.llm import Message, build_client_from_config

    s = _settings()
    try:
        cfg, model = resolve_fortress_backend_config(s)
        client = build_client_from_config(cfg, model)
        resp = client.chat([Message("user", "Reply with the word: ok")])
        return {"ok": True, "model": model, "sample": (resp.content or "")[:120]}
    except FortressModelError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 — friendly reachability error
        return {"ok": False, "error": _friendly_llm_error(exc)}


@app.post("/api/fortress/model/models")
def list_fortress_models(req: BackendProbeRequest) -> dict:
    return _probe_models(req, _settings())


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
    """Run the full evaluation suite (common / improvement / regression / cross).

    Each entry carries its category and (for common evals) dimension so the UI can
    group them. Backward-compatible keys (name/passed/detail) are preserved.
    """
    from harness.observability.evals import run_suite

    return [
        {
            "name": r.name,
            "passed": r.passed,
            "detail": r.detail,
            "category": r.category.value,
            "dimension": r.dimension.value if r.dimension else None,
            "improvements": list(r.improvements),
        }
        for r in run_suite().results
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


# --------------------------------------------------------------------------- #
# Conversation memory: prior user<->assistant turns per (engagement, agent), so
# follow-ups ("how to fix it?", "research it") keep context instead of forcing
# the agent to ask the user to clarify every time. In-memory for the running
# server; capped so it never grows unbounded.
# --------------------------------------------------------------------------- #
CONVERSATIONS: dict[tuple[str, str], list[dict]] = {}
_CONV_MAX_TURNS = 12


def _history_messages(key: tuple[str, str]):
    from harness.llm.base import Message

    msgs = []
    for t in CONVERSATIONS.get(key, [])[-_CONV_MAX_TURNS:]:
        msgs.append(Message("user", t["user"]))
        msgs.append(Message("assistant", t["assistant"]))
    return msgs


def _record_turn(key: tuple[str, str], user: str, assistant: str) -> None:
    if not assistant:
        return
    turns = CONVERSATIONS.setdefault(key, [])
    turns.append({"user": user, "assistant": assistant})
    if len(turns) > _CONV_MAX_TURNS:
        del turns[: len(turns) - _CONV_MAX_TURNS]


@app.post("/api/session/reset")
def session_reset(req: RunRequest) -> dict:
    """Clear the saved conversation history for this agent (start fresh)."""
    CONVERSATIONS.pop((req.engagement, req.fte), None)
    return {"ok": True}


@app.post("/api/session/stream")
def session_stream(req: RunRequest) -> StreamingResponse:
    """Stream the think->act->observe loop live over SSE."""
    runnable = _build_runnable(req)
    key = getattr(runnable, "_conv_key", (req.engagement, req.fte))

    def gen():
        final_content = ""
        for event in runnable.agent.run_iter(req.task):
            if event.get("type") == "final":
                final_content = event.get("content", "")
            payload = {k: v for k, v in event.items() if k != "record"}
            yield f"data: {json.dumps(payload)}\n\n"
        _record_turn(key, req.task, final_content)
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


class _ImportedAgentPeer:
    """Adapter that lets the Manager ``delegate`` to an imported external agent.

    An imported agent is not an FTE and does not speak the A2A loop protocol — it is
    an arbitrary external program. So "activating" it means running it ONCE in the
    secure sandbox (isolated container, no internet, no real keys, source read-only)
    with the delegated task as its input, and returning whatever it printed. Exposes
    the ``.run(task) -> obj.final`` shape the broker's agent factory expects.
    """

    def __init__(self, tenant_id: str, agent_id: str) -> None:
        self.tenant_id = tenant_id
        self.agent_id = agent_id

    def run(self, task: str):
        from types import SimpleNamespace

        from harness.onboarding.sandbox_validator import run_agent

        res = run_agent(self.tenant_id, self.agent_id, task)
        if res.get("ok"):
            out = (res.get("stdout") or "").strip() or "(the agent produced no output)"
            if res.get("exit_code"):
                out += f"\n\n[sandbox exit code {res['exit_code']}]"
                err = (res.get("stderr") or "").strip()
                if err:
                    out += f"\n{err[-500:]}"
            final = out
        else:
            final = (
                f"[imported agent '{self.agent_id}' could not run] "
                f"{res.get('error', 'unknown error')}"
            )
        return SimpleNamespace(final=final)


def _imported_purpose(a: dict) -> str:
    """The imported agent's OWN purpose/description, so the Manager can tell what
    it is for and pick the right one — not just 'an imported agent'."""
    for sub in a.get("subagents", []):
        if (sub.get("purpose") or "").strip():
            return sub["purpose"].strip()
    for sk in a.get("skills", []):
        if (sk.get("description") or "").strip():
            return sk["description"].strip()
    fw = a.get("framework", {}).get("framework")
    rt = a.get("runtime", {}).get("primary_language")
    return f"imported {fw or rt or 'external'} agent"


def _delegatable_imported(tenant_id: str) -> list[dict]:
    """Approved imported agents the Manager may activate (APPROVED or READY)."""
    out: list[dict] = []
    for rec in _controller().registry.list_for_tenant(tenant_id):
        if rec.get("status") not in ("APPROVED", "READY"):
            continue
        a = rec.get("analysis", {})
        fw = a.get("framework", {}).get("framework")
        rt = a.get("runtime", {}).get("primary_language")
        purpose = _imported_purpose(a)
        out.append(
            {
                "agent_id": rec["agent_id"],
                "token": rec["agent_id"],  # the exact role used to delegate
                "framework": fw,
                "runtime": rt,
                # The agent's real purpose first, so the Manager routes correctly.
                "purpose": purpose[:280],
            }
        )
    return out


def _build_runnable(req: RunRequest):
    from harness.a2a.cards import AgentCard
    from harness.fte.manager import MANAGER_ROLE, roster_markdown
    from harness.llm import build_client_from_config
    from harness.observability import AuditLedger as _AL
    from harness.observability import SessionObserver
    from harness.runtime import build_agent, build_broker

    s = _settings()
    reg = FTERegistry.discover(s)
    fte = reg.by_role(req.fte) or next((f for f in reg.all() if f.folder_name == req.fte), None)
    if fte is None:
        raise HTTPException(status_code=404, detail=f"no FTE '{req.fte}'")
    cfg, model = fte.resolve_backend_config(s)  # honors a per-agent custom backend
    client = build_client_from_config(cfg, model)
    ws = ENGAGEMENTS_DIR / req.engagement
    ws.mkdir(parents=True, exist_ok=True)
    ledger = _AL()
    observer = SessionObserver(ledger=ledger, actor=fte.role, exporter=_otel_exporter())

    # Every session gets a broker so an agent can activate peers (the Manager
    # especially). The Manager also receives the live team roster in its context.
    def llm_for(role: str):
        f = reg.by_role(role)
        fcfg, fmdl = f.resolve_backend_config(s) if f else (cfg, model)
        return build_client_from_config(fcfg, fmdl)

    # Bridge approved IMPORTED agents in as delegatable peers (run in the sandbox).
    # FTE roles always win, so a collision never shadows a native agent.
    tenant = _tenant(None)
    imported = _delegatable_imported(tenant)
    fte_roles = {f.role for f in reg.all()}
    imported = [im for im in imported if im["token"] not in fte_roles]
    extra_cards = {
        im["token"]: AgentCard(
            role=im["token"], icon="📦", intent=im["purpose"], skills=[], callable_by_peers=True
        )
        for im in imported
    }

    def imported_factory(role: str, _depth: int):
        if role in extra_cards:
            return _ImportedAgentPeer(tenant, role)
        return None

    broker = build_broker(
        s,
        reg,
        llm_for,
        workspace=ws,
        ledger=ledger,
        extra_cards=extra_cards,
        extra_factory=imported_factory,
    )
    roster = roster_markdown(reg.all(), imported=imported) if fte.role == MANAGER_ROLE else None
    key = (req.engagement, fte.role)
    runnable = build_agent(
        fte,
        client,
        s,
        workspace=ws,
        ledger=ledger,
        observer=observer,
        broker=broker,
        roster=roster,
        conversation_history=_history_messages(key),  # prior turns -> follow-ups keep context
    )
    runnable._conv_key = key
    return runnable


_OTEL_EXPORTER: object | None = None
_OTEL_BUILT = False


def _otel_exporter():
    """Process-wide OTel exporter (built once from config), or None when disabled.

    Off by default and lazily constructed, so there is no cost — and no OTel import —
    unless an operator enabled it in settings and installed the extra.
    """
    global _OTEL_EXPORTER, _OTEL_BUILT
    if not _OTEL_BUILT:
        from harness.observability import build_exporter

        _OTEL_EXPORTER = build_exporter(_settings().harness.observability.otel)
        _OTEL_BUILT = True
    return _OTEL_EXPORTER


def _run_session(req: RunRequest):
    runnable = _build_runnable(req)
    result = runnable.run(req.task)
    _record_turn(getattr(runnable, "_conv_key", (req.engagement, req.fte)), req.task, result.final)
    if runnable.observer is not None:
        runnable.observer.flush()  # ship trace/metrics to OTel if enabled (else no-op)
    return result, runnable.observer


# --------------------------------------------------------------------------- #
# Agent Auto-Onboarding: import ANY agent, govern it from the outside.
# The imported source is sealed read-only and never modified; all governance is
# generated externally. Sessions run server-side through the same controller, so
# the client is never trusted (tenant isolation + deny-by-default are enforced here).
# --------------------------------------------------------------------------- #
def _controller() -> ImportController:
    return ImportController(ledger=AuditLedger())


def _tenant(tenant_id: str | None) -> str:
    # Single-tenant default; multi-tenant callers pass an explicit, validated id.
    return _ob_paths.validate_id(tenant_id or "default", kind="tenant_id")


def _require_agent(tenant_id: str, agent_id: str) -> dict:
    rec = _controller().registry.load(tenant_id, agent_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"no agent '{agent_id}'")
    return rec


# --------------------------------------------------------------------------- #
# Per-agent host port: every imported agent gets its OWN port so that, when run
# in Docker, it is reachable on a port distinct from every other agent. Ports are
# auto-assigned from a range, persisted on the record, editable, and validated to
# be unique (a conflicting choice is rejected until the operator picks a free one).
# --------------------------------------------------------------------------- #
_AGENT_PORT_RANGE = (8100, 8199)


def _assigned_ports(tenant_id: str, exclude: str | None = None) -> dict[int, str]:
    """{port: agent_id} across all imported agents (optionally excluding one)."""
    out: dict[int, str] = {}
    for rec in _controller().registry.list_for_tenant(tenant_id):
        if rec["agent_id"] == exclude:
            continue
        p = rec.get("port")
        if isinstance(p, int):
            out[p] = rec["agent_id"]
    return out


def _ensure_agent_port(tenant_id: str, rec: dict) -> int:
    """Assign a unique free port to this agent if it has none (persisted)."""
    if isinstance(rec.get("port"), int):
        return rec["port"]
    used = set(_assigned_ports(tenant_id, exclude=rec["agent_id"]))
    lo, hi = _AGENT_PORT_RANGE
    for p in range(lo, hi + 1):
        if p not in used:
            rec["port"] = p
            _controller().registry.save_dict(rec)
            return p
    raise HTTPException(status_code=409, detail="no free port available in range")


def _summary(rec: dict) -> dict:
    a = rec.get("analysis", {})
    return {
        "agent_id": rec["agent_id"],
        "tenant_id": rec["tenant_id"],
        "status": rec["status"],
        "source_type": rec.get("source_type"),
        "runtime": a.get("runtime", {}).get("primary_language"),
        "framework": a.get("framework", {}).get("framework"),
        "risk": a.get("risk", {}).get("level"),
        "recommended_profile": a.get("risk", {}).get("recommended_profile"),
        "skills": len(a.get("skills", [])),
        "capabilities": len(a.get("capabilities", [])),
        "icon": rec.get("icon"),
        "icon_url": (f"/icons/{rec['icon']}" if rec.get("icon") else None),
        "port": rec.get("port"),
        "model_configured": bool(rec.get("model_config")),
    }


async def _materialize_upload(
    file: UploadFile | None,
    files: list[UploadFile] | None,
    path: str | None,
) -> tuple[Path, SourceType, str]:
    """Land an uploaded ZIP, a browser folder upload (many files with relative
    paths), or a server-side folder path into a temp tree and return
    ``(source_path, source_type, original_filename)``. Traversal-protected; raises
    an HTTP 400 for an empty/oversized/absent payload. Shared by import and update
    so both accept exactly the same upload shapes."""
    if file is not None:
        tmp = Path(_tempfile.mkdtemp()) / (file.filename or "agent.zip")
        tmp.write_bytes(await file.read())
        return tmp, SourceType.ZIP, file.filename or "agent.zip"
    if files:
        # Folder upload: each file's name carries its relative path
        # (webkitRelativePath, e.g. "myagent/app.py"). Rebuild the tree in a
        # temp dir (traversal-protected), strip the chosen top folder.
        from harness.onboarding.archive import _safe_join

        tmp_root = Path(_tempfile.mkdtemp())
        top, count, total = "", 0, 0
        for uf in files:
            rel = (uf.filename or "").replace("\\", "/").lstrip("/")
            if not rel or rel.endswith("/"):
                continue
            parts = rel.split("/")
            if len(parts) > 1:  # strip the chosen folder's own name
                top = top or parts[0]
                rel = "/".join(parts[1:])
            if not rel:
                continue
            data = await uf.read()
            count += 1
            total += len(data)
            if count > 20000 or total > 1_000_000_000:
                raise HTTPException(status_code=400, detail="folder too large to import")
            try:
                target = _safe_join(tmp_root, rel)
            except ArchiveSecurityError as exc:
                # a malicious relative path (traversal) — friendly 400, no stack trace
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        if count == 0:
            raise HTTPException(status_code=400, detail="the selected folder has no files")
        return tmp_root, SourceType.FOLDER, top or "agent"
    if path:
        src = Path(path)
        return src, SourceType.FOLDER, src.name
    raise HTTPException(status_code=400, detail="provide a .zip, a folder, or a folder path")


@app.post("/api/agents/import")
async def import_agent(
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
    path: str | None = Form(default=None),
    tenant_id: str | None = Form(default=None),
    agent_id: str | None = Form(default=None),
) -> dict:
    """Import an agent from an uploaded ZIP, an uploaded FOLDER (browser folder
    picker — many files with relative paths), or a server-side folder path.

    Quarantines + seals the package, runs static analysis (no execution) and returns
    the review summary. The source is never modified.
    """
    tenant = _tenant(tenant_id)
    ctrl = _controller()
    src, source_type, original_filename = await _materialize_upload(file, files, path)
    try:
        txn = ctrl.import_agent(
            src,
            source_type=source_type,
            tenant_id=tenant,
            original_filename=original_filename,
            agent_id=agent_id,
        )
    except (ImportError_, _ob_paths.UnsafeIdentifierError, ArchiveSecurityError) as exc:
        # friendly 400 — never leak a stack trace for a bad/malicious upload
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Assign this agent its own unique host port up front.
    port = None
    rec = _controller().registry.load(tenant, txn.agent_id)
    if rec is not None:
        port = _ensure_agent_port(tenant, rec)
    return {
        "import_id": txn.import_id,
        "agent_id": txn.agent_id,
        "tenant_id": tenant,
        "status": str(txn.status),
        "port": port,
    }


@app.get("/api/agents")
def list_agents(tenant_id: str | None = None) -> list[dict]:
    return [_summary(r) for r in _controller().registry.list_for_tenant(_tenant(tenant_id))]


@app.get("/api/agents/{agent_id}")
def get_agent(agent_id: str, tenant_id: str | None = None) -> dict:
    return _require_agent(_tenant(tenant_id), agent_id)


@app.get("/api/agents/{agent_id}/analysis")
def agent_analysis(agent_id: str, tenant_id: str | None = None) -> dict:
    return _require_agent(_tenant(tenant_id), agent_id).get("analysis", {})


@app.get("/api/agents/{agent_id}/capabilities")
def agent_capabilities(agent_id: str, tenant_id: str | None = None) -> dict:
    rec = _require_agent(_tenant(tenant_id), agent_id)
    return {
        "detected": [c["name"] for c in rec["analysis"]["capabilities"]],
        "approved": rec.get("approved_capabilities", []),
        "denied": rec.get("denied_capabilities", []),
    }


@app.get("/api/agents/{agent_id}/skills")
def agent_skills(agent_id: str, tenant_id: str | None = None) -> dict:
    rec = _require_agent(_tenant(tenant_id), agent_id)
    return {"skills": rec["analysis"]["skills"], "enabled": rec.get("enabled_skills", [])}


@app.get("/api/agents/{agent_id}/subagents")
def agent_subagents(agent_id: str, tenant_id: str | None = None) -> list[dict]:
    return _require_agent(_tenant(tenant_id), agent_id)["analysis"]["subagents"]


@app.get("/api/agents/{agent_id}/graph")
def agent_graph(agent_id: str, tenant_id: str | None = None) -> dict:
    return _require_agent(_tenant(tenant_id), agent_id)["analysis"]["graph"]


@app.get("/api/agents/{agent_id}/config")
def agent_config(agent_id: str, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    return _controller().generated_config(tenant, agent_id)


@app.get("/api/agents/{agent_id}/manifest")
def agent_manifest(agent_id: str, tenant_id: str | None = None) -> dict:
    """The canonical FTE manifest (agentfortress/v1 AIFTE) normalised from the imported
    agent — deny-by-default, least-agency. Read-only; reflects current approvals."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    return _controller().generated_manifest(tenant, agent_id)


@app.get("/api/agents/{agent_id}/recheck")
def agent_recheck(agent_id: str, tenant_id: str | None = None) -> dict:
    """Two-way update safety (IMP-011): re-analyse the sealed source with the current
    analyzers and diff against the stored baseline. Read-only — neither the sealed
    source nor the record is modified; widening drift is flagged as requiring
    re-approval."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    return _controller().recheck_agent(tenant, agent_id)


@app.post("/api/agents/{agent_id}/update")
async def stage_agent_update(
    agent_id: str,
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
    path: str | None = Form(default=None),
    tenant_id: str | None = Form(default=None),
) -> dict:
    """Adopt-an-agent-update (IMP-011): stage a candidate new version of an
    already-imported agent (same upload shapes as import) and return its drift vs
    the live baseline WITHOUT touching the live sealed source. The operator reviews
    the drift, then POSTs ``/update/apply`` to adopt it or ignores it to keep the
    current version. Imported source is never modified — the candidate is sealed
    separately under ``staging/``."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    src, source_type, _ = await _materialize_upload(file, files, path)
    try:
        return _controller().stage_update(tenant, agent_id, src, source_type=source_type)
    except (ImportError_, _ob_paths.UnsafeIdentifierError, ArchiveSecurityError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ApplyUpdateRequest(BaseModel):
    acknowledge_drift: bool = False
    approved_new_capabilities: list[str] = []
    enabled_new_skills: list[str] = []


@app.post("/api/agents/{agent_id}/update/apply")
def apply_agent_update(
    agent_id: str, req: ApplyUpdateRequest, tenant_id: str | None = None
) -> dict:
    """Adopt the staged candidate as the new live version. Governance carry-forward
    is deny-by-default (unchanged approvals/enables carry over; drift-added items
    stay denied unless approved here). A widening update is refused unless
    ``acknowledge_drift`` is set (fail-closed). The prior version is archived
    read-only for rollback."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    try:
        return _controller().apply_update(
            tenant,
            agent_id,
            acknowledge_drift=req.acknowledge_drift,
            approved_new_capabilities=req.approved_new_capabilities,
            enabled_new_skills=req.enabled_new_skills,
        )
    except ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/agents/{agent_id}/versions")
def agent_versions(agent_id: str, tenant_id: str | None = None) -> dict:
    """List the live version and any archived prior versions available for rollback."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    return _controller().list_versions(tenant, agent_id)


class RollbackRequest(BaseModel):
    to_seq: int


@app.post("/api/agents/{agent_id}/rollback")
def rollback_agent(agent_id: str, req: RollbackRequest, tenant_id: str | None = None) -> dict:
    """Restore a previously archived version as the new live version. The current
    live version is archived first; fully reversible."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    try:
        return _controller().rollback(tenant, agent_id, req.to_seq)
    except ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ApproveRequest(BaseModel):
    enabled_skills: list[str] = []
    approved_capabilities: list[str] = []


@app.post("/api/agents/{agent_id}/approve")
def approve_agent(agent_id: str, req: ApproveRequest, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    rec = _controller().approve(
        tenant,
        agent_id,
        enabled_skills=req.enabled_skills,
        approved_capabilities=req.approved_capabilities,
    )
    return _summary(rec)


class RejectRequest(BaseModel):
    reason: str = ""


@app.post("/api/agents/{agent_id}/reject")
def reject_agent(agent_id: str, req: RejectRequest, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    return _summary(_controller().reject(tenant, agent_id, reason=req.reason))


@app.post("/api/agents/{agent_id}/skills/{skill_id}/enable")
def enable_skill(agent_id: str, skill_id: str, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    try:
        _controller().set_skill_state(tenant, agent_id, skill_id, enable=True)
    except ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "skill_id": skill_id, "state": "ENABLED"}


@app.post("/api/agents/{agent_id}/skills/{skill_id}/disable")
def disable_skill(agent_id: str, skill_id: str, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    try:
        _controller().set_skill_state(tenant, agent_id, skill_id, enable=False)
    except ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "skill_id": skill_id, "state": "DISABLED"}


@app.get("/api/sandbox/status")
def sandbox_status() -> dict:
    """Whether the dynamic (Docker) sandbox is available for live validation."""
    from harness.onboarding.sandbox_validator import docker_available

    ok, detail = docker_available()
    return {"docker_available": ok, "detail": detail}


class AgentValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dynamic: bool = False  # run the agent in a Docker sandbox?
    network: str = "observe"  # "observe" (watch + deny egress) | "deny" (no net)


@app.post("/api/agents/{agent_id}/validate")
def validate_agent(
    agent_id: str, req: AgentValidateRequest | None = None, tenant_id: str | None = None
) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    req = req or AgentValidateRequest()
    from harness.onboarding.sandbox_validator import make_validator

    sandbox = make_validator(req.dynamic, req.network) if req.dynamic else None
    rec = _controller().validate(tenant, agent_id, sandbox=sandbox)
    return {"status": rec["status"], "validation": rec.get("validation", {})}


@app.get("/api/agents/{agent_id}/validation")
def get_validation(agent_id: str, tenant_id: str | None = None) -> dict:
    return _require_agent(_tenant(tenant_id), agent_id).get("validation", {})


@app.delete("/api/agents/{agent_id}")
def delete_agent(agent_id: str, tenant_id: str | None = None) -> dict:
    """Remove an imported agent end to end (sealed source, record, generated config)."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    try:
        return _controller().delete(tenant, agent_id)
    except ImportError_ as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _imported_model_view(rec: dict, s) -> dict:
    """Model-governance view for an imported agent (same shape as the FTE picker)."""
    mc = rec.get("model_config")
    out = {
        "folder": rec["agent_id"],
        "role": rec["agent_id"],
        "configured": bool(mc),
        "suggested": "",
        "catalog": _backend_catalog(s),
    }
    if not mc:
        out["current"] = None
        return out
    name = mc.get("backend", "custom")
    if name == "custom":
        key_env, base_url, label = (
            mc.get("api_key_env"),
            mc.get("base_url"),
            (mc.get("label") or "Custom"),
        )
    else:
        be = s.harness.backends.get(name)
        key_env = be.api_key_env if be else None
        base_url = be.base_url if be else None
        label = be.label if be else name
    key_present = key_env is None or bool(os.environ.get(key_env))
    out["current"] = {
        "backend": name,
        "model": mc.get("model"),
        "label": label,
        "base_url": base_url,
        "api_key_env": key_env,
        "key_present": key_present,
    }
    return out


class AgentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = ""


@app.post("/api/agents/{agent_id}/run")
def run_imported_agent(agent_id: str, req: AgentRunRequest, tenant_id: str | None = None) -> dict:
    """Run an imported agent once in the secure sandbox with a message (Docker-gated)."""
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    from harness.onboarding.sandbox_validator import run_agent

    return run_agent(tenant, agent_id, req.message)


@app.post("/api/agents/{agent_id}/icon")
def set_agent_icon(agent_id: str, req: IconRequest, tenant_id: str | None = None) -> dict:
    """Set the sidebar icon for an imported agent (persisted in its record)."""
    tenant = _tenant(tenant_id)
    if req.icon not in _available_icons():
        raise HTTPException(status_code=400, detail=f"unknown icon '{req.icon}'")
    rec = _require_agent(tenant, agent_id)
    rec["icon"] = req.icon
    _controller().registry.save_dict(rec)
    return {"ok": True, "icon": req.icon, "icon_url": f"/icons/{req.icon}"}


@app.get("/api/agents/{agent_id}/model")
def get_agent_model(agent_id: str, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    return _imported_model_view(_require_agent(tenant, agent_id), _settings())


@app.put("/api/agents/{agent_id}/model")
def set_agent_model(agent_id: str, req: BackendRequest, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    s = _settings()
    state, error = _build_model_state(req, s)
    if error:
        return {"ok": False, "error": error}
    rec = _controller().set_model(
        tenant,
        agent_id,
        {
            "backend": req.backend,
            "model": state.model,
            "base_url": state.base_url,
            "api_key_env": state.api_key_env,
            "label": state.label,
        },
    )
    return {"ok": True, **_imported_model_view(rec, s)}


@app.post("/api/agents/{agent_id}/model/models")
def list_agent_models(
    agent_id: str, req: BackendProbeRequest, tenant_id: str | None = None
) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    from harness.fortress_model import is_configured  # same harness-level gate as the FTE fetch

    if not is_configured():
        return {
            "ok": False,
            "needs_fortress_model": True,
            "error": "Model discovery is a harness-level task. Configure the Fortress "
            "system model first (Fortress → System Model), then fetch.",
        }
    return _probe_models(req, _settings())


@app.post("/api/agents/{agent_id}/model/test")
def test_agent_model(agent_id: str, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    rec = _require_agent(tenant, agent_id)
    mc = rec.get("model_config")
    if not mc:
        return {"ok": False, "error": "no model configured for this agent yet"}
    from harness.config import BackendConfig
    from harness.llm import Message, build_client_from_config

    s = _settings()
    try:
        if mc.get("backend") == "custom":
            cfg = BackendConfig(
                label=mc.get("label") or "Custom",
                default_model=mc["model"],
                base_url=mc.get("base_url"),
                api_key_env=mc.get("api_key_env"),
            )
        else:
            cfg = s.harness.backend(mc["backend"])
        client = build_client_from_config(cfg, mc["model"])
        resp = client.chat([Message("user", "Reply with the word: ok")])
        return {"ok": True, "model": mc["model"], "sample": (resp.content or "")[:120]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": _friendly_llm_error(exc)}


@app.get("/api/agents/{agent_id}/port")
def get_agent_port(agent_id: str, tenant_id: str | None = None) -> dict:
    """This agent's host port (auto-assigned if unset) + which ports are taken."""
    tenant = _tenant(tenant_id)
    rec = _require_agent(tenant, agent_id)
    port = _ensure_agent_port(tenant, rec)
    return {
        "agent_id": agent_id,
        "port": port,
        "range": list(_AGENT_PORT_RANGE),
        "used": _assigned_ports(tenant, exclude=agent_id),  # {port: agent_id}
    }


class PortRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    port: int


@app.put("/api/agents/{agent_id}/port")
def set_agent_port(agent_id: str, req: PortRequest, tenant_id: str | None = None) -> dict:
    """Change this agent's host port. Rejected (with a reason) if out of range or
    already used by another agent — the caller must pick a free one."""
    tenant = _tenant(tenant_id)
    rec = _require_agent(tenant, agent_id)
    lo, hi = _AGENT_PORT_RANGE
    if not (lo <= req.port <= hi):
        return {"ok": False, "error": f"Port must be between {lo} and {hi}."}
    used = _assigned_ports(tenant, exclude=agent_id)
    if req.port in used:
        return {
            "ok": False,
            "error": f"Port {req.port} is already used by '{used[req.port]}'. "
            f"Choose a different, non-conflicting port.",
        }
    rec["port"] = req.port
    _controller().registry.save_dict(rec)
    return {"ok": True, "port": req.port}


@app.get("/api/agents/{agent_id}/integrity")
def agent_integrity(agent_id: str, tenant_id: str | None = None) -> dict:
    tenant = _tenant(tenant_id)
    _require_agent(tenant, agent_id)
    return _controller().verify_integrity(tenant, agent_id)


@app.get("/api/agents/{agent_id}/audit")
def agent_audit(agent_id: str, tenant_id: str | None = None, limit: int = 200) -> list[dict]:
    tenant = _tenant(tenant_id)
    return [
        e
        for e in AuditLedger().read(limit=2000)
        if e.get("type") == "agent_onboarding"
        and e.get("agent_id") == agent_id
        and e.get("tenant_id") == tenant
    ][-limit:]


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
