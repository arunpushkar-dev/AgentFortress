"""Filesystem layout for Agent Auto-Onboarding — strict source/runtime separation.

The imported agent's original bytes live under ``imports_root`` and are only ever
*read*. Everything the Fortress generates (config, workspace, tmp) lives under a
separate ``runtime_root``. Fortress-generated files are NEVER written under an
``original/`` directory — that is the immutability guarantee made physical.

Both roots are env-overridable so tests (and alternate deployments) never touch a
developer's working tree. Tenant isolation is path-structural: every artifact is
addressed ``<root>/<tenant_id>/<agent_id>/...`` and ids are validated so a crafted
id cannot traverse out of its tenant subtree.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from harness.config import REPO_ROOT

_DEFAULT_IMPORTS_ROOT = REPO_ROOT / ".harness" / "imports"
_DEFAULT_RUNTIME_ROOT = REPO_ROOT / ".harness" / "agent_runtime"

# A conservative id charset — no path separators, no dots-only, no traversal.
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class UnsafeIdentifierError(ValueError):
    """Raised when a tenant_id / agent_id / import_id could escape its subtree."""


def imports_root() -> Path:
    override = os.environ.get("AGENTFORTRESS_IMPORTS_DIR")
    return Path(override) if override else _DEFAULT_IMPORTS_ROOT


def runtime_root() -> Path:
    override = os.environ.get("AGENTFORTRESS_AGENT_RUNTIME_DIR")
    return Path(override) if override else _DEFAULT_RUNTIME_ROOT


def validate_id(value: str, *, kind: str = "id") -> str:
    """Reject anything that is not a flat, traversal-safe identifier."""
    if not isinstance(value, str) or not _SAFE_ID.match(value) or value in (".", ".."):
        raise UnsafeIdentifierError(f"unsafe {kind}: {value!r}")
    return value


def agent_import_dir(tenant_id: str, agent_id: str) -> Path:
    """``<imports_root>/<tenant>/<agent>`` — holds the sealed original + records."""
    validate_id(tenant_id, kind="tenant_id")
    validate_id(agent_id, kind="agent_id")
    return imports_root() / tenant_id / agent_id


def original_dir(tenant_id: str, agent_id: str) -> Path:
    """The immutable, read-only copy of the uploaded agent. Never written to again."""
    return agent_import_dir(tenant_id, agent_id) / "original"


def record_path(tenant_id: str, agent_id: str) -> Path:
    """The JSON record (transaction + integrity + analysis) for this import."""
    return agent_import_dir(tenant_id, agent_id) / "import.json"


# --- update-safety: staging + versioned archive (immutability preserved) ----- #
# ``original/`` + ``import.json`` are always the CURRENT LIVE version. A candidate
# update is sealed under ``staging/`` (never overwriting the live seal); on adopt the
# prior live version is archived read-only under ``versions/<seq>/`` and the candidate
# is promoted to ``original/``. Each version's sealed tree is immutable once written.
def staging_dir(tenant_id: str, agent_id: str) -> Path:
    return agent_import_dir(tenant_id, agent_id) / "staging"


def staging_original_dir(tenant_id: str, agent_id: str) -> Path:
    return staging_dir(tenant_id, agent_id) / "original"


def staging_record_path(tenant_id: str, agent_id: str) -> Path:
    return staging_dir(tenant_id, agent_id) / "stage.json"


def versions_dir(tenant_id: str, agent_id: str) -> Path:
    return agent_import_dir(tenant_id, agent_id) / "versions"


def version_dir(tenant_id: str, agent_id: str, seq: int) -> Path:
    """An archived prior version: ``<agent>/versions/<seq>/`` (seq is an integer)."""
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise UnsafeIdentifierError(f"unsafe version seq: {seq!r}")
    return versions_dir(tenant_id, agent_id) / str(seq)


def agent_runtime_dir(tenant_id: str, agent_id: str) -> Path:
    """``<runtime_root>/<tenant>/<agent>`` — Fortress-generated, separate from source."""
    validate_id(tenant_id, kind="tenant_id")
    validate_id(agent_id, kind="agent_id")
    return runtime_root() / tenant_id / agent_id


def config_dir(tenant_id: str, agent_id: str) -> Path:
    return agent_runtime_dir(tenant_id, agent_id) / "config"


def workspace_dir(tenant_id: str, agent_id: str) -> Path:
    return agent_runtime_dir(tenant_id, agent_id) / "workspace"


def tmp_dir(tenant_id: str, agent_id: str) -> Path:
    return agent_runtime_dir(tenant_id, agent_id) / "tmp"
