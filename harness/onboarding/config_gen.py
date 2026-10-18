"""Configuration Generator — emit Fortress governance OUTSIDE the imported agent.

Given the analysis + the operator's authorization surfaces, produce the Fortress
policy documents (deny-by-default) and write them under the *runtime* config dir
— never under ``original/``. The returned dict is also what the API/UI render.

Secure defaults: network egress ``deny`` with only detected destinations listed
(not granted); source mounted read-only; detected capabilities listed but only
``approved_capabilities`` authorized; skills listed but only ``enabled_skills``
active; secrets referenced by name only (values never emitted).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from harness.onboarding import paths
from harness.onboarding.models import ImportTransaction


def generate_config(txn: ImportTransaction) -> dict[str, dict]:
    a = txn.analysis
    agent_block = {
        "agent": {
            "id": txn.agent_id,
            "tenant": txn.tenant_id,
            "version": txn.agent_version,
            "identity": f"agent://{txn.tenant_id}/{txn.agent_id}/v{txn.agent_version}",
            "source_hash": txn.integrity.agent_package_hash,
            "runtime": a.runtime.primary_language or "unknown",
            "entrypoint": a.runtime.entrypoint,
            "entrypoint_confidence": str(a.runtime.entrypoint_confidence),
        },
        "framework": {"name": a.framework.framework, "version": a.framework.framework_version},
        "governance": {
            "recommended_profile": str(a.risk.recommended_profile),
            "risk_level": str(a.risk.level),
            "reasons": a.risk.reasons,
        },
    }
    model_policy = {
        "models": {
            "default": "deny",
            "detected": [{"provider": m.provider, "model": m.model} for m in a.models],
            "governed": True,
            "note": "Model traffic governed via egress proxy / endpoint config; source unchanged.",
        }
    }
    tool_policy = {
        "tools": {
            "default": "deny",
            # detection != authorization — detected vs approved are distinct lists
            "detected_capabilities": sorted({c.name for c in a.capabilities}),
            "approved_capabilities": sorted(set(txn.approved_capabilities)),
            "denied_capabilities": sorted(set(txn.denied_capabilities)),
            "detected_tools": [
                {"name": t.name, "kind": t.kind, "capabilities": t.capabilities} for t in a.tools
            ],
        }
    }
    skill_policy = {
        "skills": {
            "detected": [s.skill_id for s in a.skills],
            "enabled": sorted(set(txn.enabled_skills)),
            "permissions": txn.skill_permissions,
            "integrity": [
                {"skill": s.skill_id, "version": s.version, "hash": s.skill_hash} for s in a.skills
            ],
        }
    }
    network_policy = {
        "network": {
            "default": "deny",  # never auto-grant internet
            "detected_destinations": [
                {"host": n.destination, "kind": str(n.kind), "port": n.port} for n in a.network
            ],
            "approved_destinations": [],
        }
    }
    data_policy = {
        "data": {
            "detected_classifications": sorted({str(d.data_class) for d in a.data}),
            "default": "deny",
        }
    }
    secrets_policy = {
        "secrets": {
            "references": [s.variable_name for s in a.secrets if not s.hardcoded_finding],
            "injection": "runtime_env",  # Fortress provides values at runtime, never in source
            "never_logged": True,
        }
    }
    runtime_policy = {
        "runtime": {
            "filesystem": {"source": "read_only", "workspace": "read_write", "tmp": "ephemeral"},
            "process": {
                "shell_execute": (
                    "deny"
                    if any(p.operation in ("subprocess", "os.system") for p in a.processes)
                    else "n/a"
                ),
                "privileged": "deny",
            },
            "limits": {
                "cpu": "restricted",
                "memory": "restricted",
                "timeout_seconds": 300,
                "max_processes": 16,
            },
            "integrity": {
                "verify_on_start": True,
                "on_mismatch": "BLOCK",
                "code": "AGENT_INTEGRITY_MISMATCH",
            },
        }
    }
    return {
        "fortress-generated.yaml": agent_block,
        "model-policy.yaml": model_policy,
        "tool-policy.yaml": tool_policy,
        "skill-policy.yaml": skill_policy,
        "network-policy.yaml": network_policy,
        "data-policy.yaml": data_policy,
        "secrets-policy.yaml": secrets_policy,
        "runtime-policy.yaml": runtime_policy,
    }


def write_config(txn: ImportTransaction, config: dict[str, dict] | None = None) -> Path:
    """Write the generated policy documents to the runtime config dir. Returns it.

    This NEVER writes under the sealed ``original/`` tree — only under
    ``<runtime_root>/<tenant>/<agent>/config/``.
    """
    config = config or generate_config(txn)
    cfg_dir = paths.config_dir(txn.tenant_id, txn.agent_id)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    # also pre-create the governed workspace + ephemeral tmp
    paths.workspace_dir(txn.tenant_id, txn.agent_id).mkdir(parents=True, exist_ok=True)
    paths.tmp_dir(txn.tenant_id, txn.agent_id).mkdir(parents=True, exist_ok=True)
    for filename, body in config.items():
        (cfg_dir / filename).write_text(
            yaml.safe_dump(body, sort_keys=False, default_flow_style=False), encoding="utf-8"
        )
    return cfg_dir
