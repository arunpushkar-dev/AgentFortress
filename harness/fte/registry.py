"""AI FTE runtime objects + registry.

The registry discovers the portable agent folders under ``ftes/``, validates
each manifest against the fortress settings (its guardrail profile and suggested
backend must exist), and hands back ready-to-run :class:`FTE` objects. It stays
generic: it never inspects what an FTE *does*, only that it is well-formed.
"""

from __future__ import annotations

from pathlib import Path

from harness.config import REPO_ROOT, Settings
from harness.fte.manifest import FTEManifest, ManifestError, load_manifest
from harness.fte.state import FTEState, load_fte_state

FTES_DIR = REPO_ROOT / "ftes"


class FTE:
    """A loaded, validated agent: its manifest, folder, and resolved context."""

    def __init__(self, folder: Path, manifest: FTEManifest) -> None:
        self.folder = folder
        self.folder_name = folder.name
        self.manifest = manifest

    # --- identity conveniences ------------------------------------------------
    @property
    def role(self) -> str:
        return self.manifest.identity.role

    @property
    def icon(self) -> str:
        return self.manifest.identity.icon

    @property
    def intent(self) -> str:
        return self.manifest.intent.strip()

    @property
    def guardrail_profile(self) -> str:
        return self.manifest.guardrails.profile

    # --- context --------------------------------------------------------------
    def system_prompt_text(self) -> str:
        """Read the FTE's system prompt file (the four jobs)."""
        path = self.folder / self.manifest.context.system_prompt
        if not path.exists():
            raise ManifestError(f"{self.folder_name}: system prompt not found at {path}")
        return path.read_text(encoding="utf-8")

    def static_context(self) -> list[str]:
        """Read any always-on static context files declared by the manifest."""
        texts: list[str] = []
        for rel in self.manifest.context.static_files:
            p = self.folder / rel
            if not p.exists():
                raise ManifestError(f"{self.folder_name}: static file not found at {p}")
            texts.append(p.read_text(encoding="utf-8"))
        return texts

    # --- backend resolution (the persisted wizard choice) ---------------------
    def persisted_state(self, state_dir: Path | None = None) -> FTEState | None:
        return load_fte_state(self.folder_name, state_dir)

    def is_configured(self, state_dir: Path | None = None) -> bool:
        return self.persisted_state(state_dir) is not None

    def resolve_backend(self, settings: Settings, state_dir: Path | None = None) -> tuple[str, str]:
        """Return (backend_name, model): the persisted choice, else the suggestion.

        The persisted wizard choice always wins. With no persisted state we fall
        back to the manifest's *suggested* backend and that backend's default
        model - useful for display and dry runs, but the wizard should still run
        before a live session so the choice is explicit and recorded.
        """
        state = self.persisted_state(state_dir)
        if state is not None:
            return state.backend, state.model
        suggested = self.manifest.backend.suggested
        backend = settings.harness.backend(suggested)  # raises if unknown
        return suggested, backend.default_model

    def resolve_backend_config(self, settings: Settings, state_dir: Path | None = None):
        """Return (BackendConfig, model) honoring a per-agent *custom* backend.

        A custom backend is materialized from the persisted state (operator-defined
        OpenAI-compatible endpoint); otherwise the named catalog backend is used.
        This is what the API/runtime build a client from, so any provider the
        operator configures per agent is supported without editing the catalog.
        """
        from harness.config import BackendConfig

        state = self.persisted_state(state_dir)
        if state is not None and state.backend == "custom":
            cfg = BackendConfig(
                label=state.label or "Custom",
                default_model=state.model,
                base_url=state.base_url,
                api_key_env=state.api_key_env,
            )
            return cfg, state.model
        name, model = self.resolve_backend(settings, state_dir)
        return settings.harness.backend(name), model


class FTERegistry:
    """Discovers and holds every valid FTE under ``ftes/``."""

    def __init__(self, ftes: list[FTE]) -> None:
        self._by_folder = {f.folder_name: f for f in ftes}
        self._by_role: dict[str, FTE] = {}
        for f in ftes:
            # First writer wins; duplicate roles are flagged at discovery time.
            self._by_role.setdefault(f.role, f)

    @classmethod
    def discover(cls, settings: Settings, ftes_dir: Path | None = None) -> FTERegistry:
        ftes_dir = ftes_dir or FTES_DIR
        loaded: list[FTE] = []
        seen_roles: dict[str, str] = {}
        # Discover at any depth so crews can be grouped in a subfolder
        # (e.g. ftes/pentest/recon/agent.yaml) as well as ftes/<name>/agent.yaml.
        for manifest_path in sorted(ftes_dir.rglob("agent.yaml")):
            folder = manifest_path.parent
            manifest = load_manifest(folder)

            # Cross-check the manifest against fortress settings (fail loud).
            if manifest.guardrails.profile not in settings.guardrail_profiles:
                raise ManifestError(
                    f"{folder.name}: guardrail profile '{manifest.guardrails.profile}' "
                    f"is not defined in settings/guardrails/"
                )
            if manifest.backend.suggested not in settings.harness.backends:
                raise ManifestError(
                    f"{folder.name}: suggested backend '{manifest.backend.suggested}' "
                    f"is not in the backend catalog"
                )
            role = manifest.identity.role
            if role in seen_roles:
                raise ManifestError(
                    f"Duplicate FTE role '{role}' in both '{seen_roles[role]}' and "
                    f"'{folder.name}'. Roles must be unique so peers/humans can select by role."
                )
            seen_roles[role] = folder.name
            loaded.append(FTE(folder, manifest))

        # The built-in Manager orchestrator is ALWAYS present (and placed first),
        # synthesised from an embedded default if no Manager folder is discovered.
        from harness.fte.manager import ensure_manager

        loaded = ensure_manager(loaded)
        return cls(loaded)

    def all(self) -> list[FTE]:
        return list(self._by_folder.values())

    def get(self, folder_name: str) -> FTE:
        try:
            return self._by_folder[folder_name]
        except KeyError:
            known = ", ".join(sorted(self._by_folder)) or "(none)"
            raise ManifestError(f"No FTE folder '{folder_name}'. Known: {known}") from None

    def by_role(self, role: str) -> FTE | None:
        return self._by_role.get(role)

    def __len__(self) -> int:
        return len(self._by_folder)
