"""Canonical FTE-manifest generator — normalise an imported agent into the
Fortress's own portable agent contract (`agentfortress/v1` / `AIFTE`).

The onboarding pipeline detects *what* an imported agent is and emits deny-by-default
policy documents (`config_gen.py`). This module adds the final normalisation step from
the IMP-011 design: turn the analysis + the operator's approvals into a **canonical FTE
manifest** — the same shape as a hand-written `ftes/<name>/agent.yaml` — so a foreign
agent becomes a first-class, portable AgentFortress FTE, governed like any other.

Two invariants hold by construction:

  * **Least agency (deny-by-default).** ``tools.allow`` is derived ONLY from the
    operator-*approved* capabilities (a fresh import approves nothing → empty allow),
    mapped through an explicit, conservative capability→tool table; an unmapped or
    unapproved capability grants nothing. The result is then intersected with the
    chosen guardrail profile's own allow-list, so the manifest can never request a tool
    the profile forbids (the fortress-wide least-agency rule: an FTE's ``tools.allow``
    must be a subset of its profile's ``tools.allow``).
  * **Generic, never tenant-coupled.** The guardrail profile is chosen by *shape*, not
    by name: among the profiles the fortress actually has, pick the **narrowest** one
    whose allow-list covers the tools the approved capabilities need. No tenant profile
    name (e.g. a pentest profile) is ever hardcoded in `harness/`.

The generated manifest is written under the agent's *runtime* config dir — never under
the sealed ``original/`` tree. The imported source is not modified.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from harness.onboarding import paths
from harness.onboarding.execution import execution_profile
from harness.onboarding.models import ImportTransaction

API_VERSION = "agentfortress/v1"
KIND = "AIFTE"

# Explicit, conservative capability → Fortress tool-id mapping. Only capabilities we
# can map to a concrete, governed Fortress tool grant that tool (and only when the
# operator has approved the capability AND the chosen profile allows the tool).
# Anything not listed here grants no tool — deny-by-default.
_CAP_TOOLS: dict[str, tuple[str, ...]] = {
    "filesystem.read": ("read", "list"),
    "filesystem.write": ("write",),
    "shell.execute": ("bash",),
    "external_agent.invoke": ("delegate",),
    "cloud.api": ("http_get",),
    "web.browse": ("http_get",),
}

# Known model-provider → suggested backend. A suggestion only; the per-FTE wizard
# still chooses and persists the real backend on first run.
_PROVIDER_BACKEND = {
    "openai": "openai",
    "anthropic": "openai",  # OpenAI-compatible endpoint by default
    "google": "openai",
    "kimi": "kimi",
    "moonshot": "kimi",
}


def tools_for_capabilities(approved: list[str]) -> list[str]:
    """Map approved capabilities to the Fortress tool-ids they require (least agency)."""
    tools: set[str] = set()
    for cap in approved or []:
        tools.update(_CAP_TOOLS.get(cap, ()))
    return sorted(tools)


def select_profile(required_tools: list[str], profiles: dict[str, object]) -> str:
    """Choose the NARROWEST available guardrail profile whose allow-list covers the
    required tools. Generic (by shape, not name): guarantees the generated
    ``tools.allow`` is a subset of the profile's ``tools.allow``. Falls back to the
    profile with the widest coverage if none fully covers (still a valid reference)."""
    need = set(required_tools)
    ranked = sorted(
        profiles.items(),
        key=lambda kv: (len(getattr(kv[1].tools, "allow", []) or []), kv[0]),  # type: ignore[attr-defined]
    )
    for name, prof in ranked:
        allow = set(getattr(prof.tools, "allow", []) or [])  # type: ignore[attr-defined]
        if need <= allow:
            return name
    # No profile fully covers the need: pick the one covering the most (then narrowest).
    best = max(
        ranked,
        key=lambda kv: (
            len(need & set(getattr(kv[1].tools, "allow", []) or [])),  # type: ignore[attr-defined]
            -len(getattr(kv[1].tools, "allow", []) or []),  # type: ignore[attr-defined]
        ),
        default=(ranked[0][0] if ranked else "default", None),
    )
    return best[0]


def _profile_allow(profiles: dict[str, object], name: str) -> set[str]:
    prof = profiles.get(name)
    return set(getattr(getattr(prof, "tools", None), "allow", []) or []) if prof else set()


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            return s[:200]
    return ""


def generate_fte_manifest(
    txn: ImportTransaction, profiles: dict[str, object] | None = None
) -> dict:
    """Build the canonical FTE manifest dict for an imported, analysed agent.

    ``profiles`` is the fortress's guardrail-profile map (``Settings.guardrail_profiles``);
    loaded lazily when not supplied so callers need not thread config through.
    """
    if profiles is None:
        from harness.config import load_settings

        profiles = load_settings().guardrail_profiles

    a = txn.analysis
    framework = a.framework.framework or "unknown"
    analysis_dict = {
        "framework": {"framework": framework},
        "runtime": {"primary_language": a.runtime.primary_language},
    }
    launch = execution_profile(analysis_dict)

    approved = sorted(set(txn.approved_capabilities or []))
    required_tools = tools_for_capabilities(approved)
    profile_name = select_profile(required_tools, profiles)
    # Intersect with the chosen profile so tools.allow is ALWAYS a subset (least agency),
    # even in the fallback case where no profile fully covered the need.
    allow = sorted(set(required_tools) & _profile_allow(profiles, profile_name))

    provider = a.models[0].provider if a.models else ""
    suggested_backend = _PROVIDER_BACKEND.get(provider.lower(), "ollama")

    source_name = getattr(txn, "original_filename", "") or txn.agent_id
    description = f"{source_name} ({framework}, imported)"
    detected_caps = sorted({c.name for c in a.capabilities})
    intent = (
        f"Imported {framework} agent '{txn.agent_id}', governed by AgentFortress from the "
        f"outside (source unchanged). Launch kind: {launch.kind}. Detected capabilities: "
        + (", ".join(detected_caps) if detected_caps else "none")
        + ". Only operator-approved capabilities are granted (deny-by-default)."
    )

    manifest = {
        "apiVersion": API_VERSION,
        "kind": KIND,
        "identity": {
            "role": f"Imported-{framework}-{txn.agent_id}",
            "icon": "📦",
            "version": txn.agent_version or "0.1.0",
            "author": "agentfortress-import",
            "description": description[:300],
        },
        "intent": intent,
        "context": {"system_prompt": "system_prompt.md", "static_files": []},
        "backend": {"suggested": suggested_backend},
        # Least agency: derived from APPROVED capabilities, intersected with the profile.
        "tools": {"allow": allow},
        "guardrails": {"profile": profile_name, "overrides": {}},
        # Deny-by-default collaboration: an imported agent is not a delegation target
        # and may call no peers until an operator opts in.
        "collaboration": {"callable_by_peers": False, "may_call": []},
        "memory": {"long_term": False, "write_triggers": []},
        "resources": {"max_tokens_per_session": 200000, "max_wall_clock_seconds": 900},
    }
    return manifest


def manifest_path(tenant_id: str, agent_id: str) -> Path:
    return paths.config_dir(tenant_id, agent_id) / "fte-manifest.yaml"


def write_fte_manifest(txn: ImportTransaction, profiles: dict[str, object] | None = None) -> Path:
    """Write the canonical FTE manifest under the agent's runtime config dir. Returns
    its path. NEVER writes under the sealed ``original/`` tree."""
    manifest = generate_fte_manifest(txn, profiles)
    cfg_dir = paths.config_dir(txn.tenant_id, txn.agent_id)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    out = cfg_dir / "fte-manifest.yaml"
    out.write_text(
        yaml.safe_dump(manifest, sort_keys=False, default_flow_style=False), encoding="utf-8"
    )
    return out
