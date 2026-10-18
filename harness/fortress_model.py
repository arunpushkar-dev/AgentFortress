"""The Fortress system model — a dedicated LLM for harness-level tasks.

AgentFortress itself occasionally needs a model for *fortress-level* administrative
or security work (e.g. AI-assisted risk summaries during agent onboarding, policy
reasoning, security triage). That model is **dedicated to the harness** and is kept
strictly separate from every agent:

* It is stored in its own file (``.harness/fortress_model.json``), never under
  ``fte_state/``.
* No agent ever inherits it — :func:`resolve_fortress_backend_config` reads only
  this store, and an agent's ``resolve_backend_config`` reads only its own state.
* It has **no silent fallback**: if it isn't configured, harness features that need
  it must fail with a clear, actionable error (enterprise behaviour — never quietly
  borrow an agent's model or default to something unexpected).

Reuses the same per-backend state shape (:class:`FTEState`) and the backend catalog
in ``settings/harness.yaml``; a secret value is never stored here (only the env-var
name that holds it).
"""

from __future__ import annotations

import os
from pathlib import Path

from harness.config import REPO_ROOT, BackendConfig, Settings
from harness.fte.state import FTEState

_DEFAULT_PATH = REPO_ROOT / ".harness" / "fortress_model.json"


class FortressModelError(RuntimeError):
    """Raised when the Fortress system model is needed but not configured."""


def fortress_model_path() -> Path:
    """Resolve the Fortress system-model config path (env override wins)."""
    override = os.environ.get("AGENTFORTRESS_FORTRESS_MODEL")
    return Path(override) if override else _DEFAULT_PATH


def load_fortress_model() -> FTEState | None:
    """Return the configured Fortress system model, or None if unset."""
    path = fortress_model_path()
    if not path.exists():
        return None
    return FTEState.model_validate_json(path.read_text(encoding="utf-8"))


def save_fortress_model(state: FTEState) -> Path:
    path = fortress_model_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    return path


def clear_fortress_model() -> None:
    path = fortress_model_path()
    if path.exists():
        path.unlink()


def is_configured() -> bool:
    return load_fortress_model() is not None


def resolve_fortress_backend_config(settings: Settings) -> tuple[BackendConfig, str]:
    """Return (BackendConfig, model) for the Fortress system model.

    Raises :class:`FortressModelError` when unconfigured — the harness must surface
    a clear "configure the Fortress system model" message rather than fall back.
    Never reads any agent's state, and no agent path reads this one.
    """
    state = load_fortress_model()
    if state is None:
        raise FortressModelError(
            "The Fortress system model is not configured. An administrator must set a "
            "dedicated model for harness-level tasks (Fortress → System Model)."
        )
    if state.backend == "custom":
        cfg = BackendConfig(
            label=state.label or "Fortress Custom",
            default_model=state.model,
            base_url=state.base_url,
            api_key_env=state.api_key_env,
        )
        return cfg, state.model
    return settings.harness.backend(state.backend), state.model  # raises if unknown
