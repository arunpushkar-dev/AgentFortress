"""Per-FTE runtime state (the persisted backend choice from the setup wizard).

The backend an operator picks for an FTE is a *fortress-local* decision, so we
keep it OUT of the portable agent folder (which must stay drop-in clean) and in
the runtime state dir ``.harness/fte_state/<folder>.json`` instead. That way
zipping ``ftes/<name>/`` and moving it to another fortress carries no host- or
operator-specific choices with it.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from harness.config import REPO_ROOT

# Default location; overridable via env so tests (and alternate deployments)
# never write into the developer's working tree.
_DEFAULT_STATE_DIR = REPO_ROOT / ".harness" / "fte_state"


def state_dir() -> Path:
    """Resolve the runtime state directory (env override wins)."""
    override = os.environ.get("AGENTFORTRESS_STATE_DIR")
    return Path(override) if override else _DEFAULT_STATE_DIR


class FTEState(BaseModel):
    """What the per-agent model wizard persists per FTE.

    ``backend`` is a catalog name (``settings/harness.yaml`` → ``backends``) or the
    literal ``"custom"`` for an operator-defined OpenAI-compatible endpoint. For a
    custom backend the connection is fully described here (``base_url`` + optional
    ``api_key_env`` + ``label``). A secret VALUE is never stored here — only the
    NAME of the env var that holds it (the value lives in ``.env`` / the host env).
    """

    model_config = ConfigDict(extra="forbid")

    backend: str
    model: str
    # Only meaningful when backend == "custom":
    base_url: str | None = None
    api_key_env: str | None = None
    label: str | None = None


def _state_path(folder_name: str, state_dir_override: Path | None = None) -> Path:
    base = state_dir_override or state_dir()
    return base / f"{folder_name}.json"


def load_fte_state(folder_name: str, state_dir_override: Path | None = None) -> FTEState | None:
    """Return the persisted state for an FTE, or None if it hasn't been set up."""
    path = _state_path(folder_name, state_dir_override)
    if not path.exists():
        return None
    return FTEState.model_validate_json(path.read_text(encoding="utf-8"))


def save_fte_state(
    folder_name: str, state: FTEState, state_dir_override: Path | None = None
) -> Path:
    """Persist the setup wizard's choice for an FTE (creates the dir on demand)."""
    path = _state_path(folder_name, state_dir_override)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    return path
