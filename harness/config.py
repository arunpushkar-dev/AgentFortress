"""AgentFortress :: harness.config

Loads and validates the fortress's operator-editable settings from ``settings/``.

Design rules honoured here (see the master brief, section 2):
  * Configurable, not hard-coded  - every knob lives in YAML under ``settings/``.
  * Fail-closed / fail-loud        - invalid config raises immediately with a
    clear message instead of silently using a surprising default.
  * Generic                        - nothing here knows what an FTE *does*.

This module is intentionally the ONLY place that knows the on-disk shape of the
settings files. Everything else in the harness consumes typed Pydantic models.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

# --------------------------------------------------------------------------- #
# Path resolution
# --------------------------------------------------------------------------- #

# Repo root = the directory two levels up from this file (harness/config.py).
REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_DIR = REPO_ROOT / "settings"


def _load_dotenv(path: Path | None = None) -> None:
    """Load ``REPO_ROOT/.env`` into ``os.environ`` (dependency-free).

    Backend API keys are read from the process environment by name
    (``backends.<name>.api_key_env``). Developers keep those keys in a local
    ``.env`` (gitignored) per ``.env.example``; without this, copying ``.env``
    would have no effect. Existing environment variables always win (an explicitly
    exported key is never overridden), and the format is simple ``KEY=VALUE`` lines
    (``#`` comments and optional surrounding quotes allowed).
    """
    path = path or (REPO_ROOT / ".env")
    try:
        if not path.exists():
            return
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:  # never override an exported value
                os.environ[key] = val
    except OSError:
        return  # a missing/unreadable .env is never fatal


# Load .env as early as possible so key_present()/get_key() see the values.
_load_dotenv()


class ConfigError(RuntimeError):
    """Raised when settings are missing or fail validation.

    We use a dedicated exception so the CLI/API can present a friendly message
    rather than a raw traceback, while still failing closed.
    """


def _read_yaml(path: Path) -> dict[str, Any]:
    """Read a YAML file into a dict, or raise a clear ConfigError."""
    if not path.exists():
        raise ConfigError(f"Settings file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:  # pragma: no cover - exercised via tests
        raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"Expected a mapping at the top of {path}, got {type(data).__name__}")
    return data


# --------------------------------------------------------------------------- #
# harness.yaml  (see brief 6.1)
# --------------------------------------------------------------------------- #


class BackendConfig(BaseModel):
    """A single entry in the LLM backend catalog.

    One OpenAI-SDK-compatible code path (added in Phase 1) serves every backend,
    so all we need to persist per backend is where to reach it and how to auth.
    """

    model_config = ConfigDict(extra="forbid")

    label: str
    default_model: str
    base_url: str | None = None
    api_key_env: str | None = None
    extra_body: dict[str, Any] = Field(default_factory=dict)
    # Extra HTTP headers sent on every request (e.g. Anthropic's required
    # `anthropic-version` on its native /models endpoint).
    extra_headers: dict[str, str] = Field(default_factory=dict)
    # Optional model suggestions shown in the per-agent model picker (editable).
    models: list[str] = Field(default_factory=list)
    # Default response cap sent on every call. Required by some OpenAI-compatible
    # providers (e.g. Anthropic's compat endpoint); harmless for the others.
    max_tokens: int = 4096

    @property
    def requires_key(self) -> bool:
        return self.api_key_env is not None

    def api_key(self) -> str | None:
        """Resolve the API key from the environment by its declared name.

        Returns None for keyless backends (e.g. Ollama). We never store secrets
        in settings - only the *name* of the env var that holds them.
        """
        if self.api_key_env is None:
            return None
        return os.environ.get(self.api_key_env)

    def key_present(self) -> bool:
        """True if this backend is keyless or its key is set in the environment."""
        return self.api_key_env is None or bool(os.environ.get(self.api_key_env))


class FortressConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = "AgentFortress"
    default_guardrail_profile: str = "default"
    require_scope_authorization: bool = True


class LoopConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_budget: int = Field(default=25, gt=0)
    delegation_depth_max: int = Field(default=3, gt=0)


class OtelConfig(BaseModel):
    """Optional OpenTelemetry export. OFF by default; zero cost when disabled.

    The OTel packages are an opt-in extra (`pip install agentfortress[otel]`), not a
    core dependency — so nothing is imported or shipped unless an operator turns this
    on AND installs the extra. See `harness/observability/otel.py`.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    # OTLP/HTTP collector base endpoint, e.g. "http://localhost:4318". Required when enabled.
    endpoint: str = ""
    service_name: str = "agentfortress"
    # Optional OTLP headers (e.g. auth token for a hosted collector).
    headers: dict[str, str] = Field(default_factory=dict)


class ObservabilityConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audit_ledger: str = ".harness/audit/ledger.jsonl"
    trace_dir: str = ".harness/traces"
    otel: OtelConfig = Field(default_factory=OtelConfig)


class HarnessSettings(BaseModel):
    """Typed view of ``settings/harness.yaml``."""

    model_config = ConfigDict(extra="forbid")

    fortress: FortressConfig
    backends: dict[str, BackendConfig]
    loop: LoopConfig = Field(default_factory=LoopConfig)
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)

    def backend(self, name: str) -> BackendConfig:
        try:
            return self.backends[name]
        except KeyError:
            known = ", ".join(sorted(self.backends)) or "(none)"
            raise ConfigError(f"Unknown backend '{name}'. Known backends: {known}") from None


def load_harness_settings(settings_dir: Path | None = None) -> HarnessSettings:
    """Load + validate ``harness.yaml``. Fails loudly on any schema violation."""
    settings_dir = settings_dir or SETTINGS_DIR
    raw = _read_yaml(settings_dir / "harness.yaml")
    try:
        return HarnessSettings.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"harness.yaml failed validation:\n{exc}") from exc


# --------------------------------------------------------------------------- #
# interaction_matrix.yaml  (see brief 6.4)
# --------------------------------------------------------------------------- #


class InteractionMatrix(BaseModel):
    """Who may delegate to whom. Default DENY: unknown pairs are refused.

    The full A2A broker (Phase 7) enforces this; Phase 0 just loads/validates it
    so operators get early feedback on typos.
    """

    model_config = ConfigDict(extra="forbid")

    allowed: dict[str, list[str]] = Field(default_factory=dict)

    def may_call(self, caller_role: str, callee_role: str) -> bool:
        """Return True iff ``caller_role`` is permitted to delegate to ``callee_role``.

        A caller mapped to ``["*"]`` may delegate to ANY role - this is how the
        built-in Manager orchestrator reaches every agent. The callee's own
        ``callable_by_peers`` flag and the delegation-depth cap still apply.
        """
        allowed = self.allowed.get(caller_role, [])
        return "*" in allowed or callee_role in allowed


def load_interaction_matrix(settings_dir: Path | None = None) -> InteractionMatrix:
    settings_dir = settings_dir or SETTINGS_DIR
    raw = _read_yaml(settings_dir / "interaction_matrix.yaml")
    # The file is a flat mapping of role -> [roles]; normalise into the model.
    for caller, callees in raw.items():
        if not isinstance(callees, list) or not all(isinstance(c, str) for c in callees):
            raise ConfigError(
                f"interaction_matrix.yaml: value for '{caller}' must be a list of role names"
            )
    return InteractionMatrix(allowed=raw)


# --------------------------------------------------------------------------- #
# guardrail profiles  (full, enforced schema lives in harness/guardrails/)
# --------------------------------------------------------------------------- #

# Imported lazily-at-module-load; guardrails.profiles depends only on pydantic,
# so there is no import cycle (config -> guardrails.profiles is one-directional).
from harness.guardrails.output.policy_config import (  # noqa: E402
    OutputPolicyError,
    OutputSecurityPolicy,
)
from harness.guardrails.profiles import GuardrailProfile  # noqa: E402
from harness.guardrails.prompt.policy_config import (  # noqa: E402
    PromptPolicyError,
    PromptSecurityPolicy,
)


def load_output_policy(settings_dir: Path | None = None) -> OutputSecurityPolicy:
    """Load the Fortress output-security policy from ``guardrails/output.yaml``.

    Optional: if absent, secure defaults (all controls on, fail-closed) apply.
    """
    settings_dir = settings_dir or SETTINGS_DIR
    path = settings_dir / "guardrails" / "output.yaml"
    if not path.exists():
        return OutputSecurityPolicy()
    raw = _read_yaml(path)
    body = raw.get("output_security", raw)
    if "version" in raw and "version" not in body:
        body = {**body, "version": str(raw["version"])}
    try:
        return OutputSecurityPolicy.model_validate(body)
    except ValidationError as exc:
        raise ConfigError(f"guardrails/output.yaml failed validation:\n{exc}") from exc


def load_prompt_policy(settings_dir: Path | None = None) -> PromptSecurityPolicy:
    """Load the Fortress prompt-security policy from ``guardrails/prompt.yaml``.

    Optional: if the file is absent, secure defaults (everything enabled,
    fail-closed) apply - backward compatible for existing deployments.
    """
    settings_dir = settings_dir or SETTINGS_DIR
    path = settings_dir / "guardrails" / "prompt.yaml"
    if not path.exists():
        return PromptSecurityPolicy()
    raw = _read_yaml(path)
    body = raw.get("prompt_security", raw)
    if "version" in raw and "version" not in body:
        body = {**body, "version": str(raw["version"])}
    try:
        return PromptSecurityPolicy.model_validate(body)
    except ValidationError as exc:
        raise ConfigError(f"guardrails/prompt.yaml failed validation:\n{exc}") from exc


def load_guardrail_profiles(settings_dir: Path | None = None) -> dict[str, GuardrailProfile]:
    """Discover and fully validate every ``settings/guardrails/*.yaml`` profile."""
    settings_dir = settings_dir or SETTINGS_DIR
    profiles_dir = settings_dir / "guardrails"
    if not profiles_dir.exists():
        raise ConfigError(f"Guardrail profiles directory not found: {profiles_dir}")

    profiles: dict[str, GuardrailProfile] = {}
    for path in sorted(profiles_dir.glob("*.yaml")):
        if path.name in ("prompt.yaml", "output.yaml"):
            continue  # reserved: the Fortress prompt/output policies, not profiles
        raw = _read_yaml(path)
        try:
            profile = GuardrailProfile.model_validate(raw)
        except ValidationError as exc:
            raise ConfigError(f"{path.name} failed validation:\n{exc}") from exc
        # The profile's declared name should match its filename to avoid confusion.
        if profile.name != path.stem:
            raise ConfigError(
                f"{path.name}: profile name '{profile.name}' does not match filename stem "
                f"'{path.stem}'. Keep them identical so references resolve predictably."
            )
        profiles[profile.name] = profile
    if not profiles:
        raise ConfigError(f"No guardrail profiles found in {profiles_dir}")
    return profiles


# --------------------------------------------------------------------------- #
# The bundle
# --------------------------------------------------------------------------- #


class Settings(BaseModel):
    """Everything the fortress needs at startup, loaded and cross-checked."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    harness: HarnessSettings
    matrix: InteractionMatrix
    guardrail_profiles: dict[str, GuardrailProfile]
    prompt_security: PromptSecurityPolicy = Field(default_factory=PromptSecurityPolicy)
    output_security: OutputSecurityPolicy = Field(default_factory=OutputSecurityPolicy)

    def validate_cross_references(self) -> None:
        """Cross-file sanity checks that a single-file schema cannot catch."""
        default = self.harness.fortress.default_guardrail_profile
        if default not in self.guardrail_profiles:
            available = ", ".join(sorted(self.guardrail_profiles))
            raise ConfigError(
                f"default_guardrail_profile '{default}' is not among the loaded profiles: "
                f"{available}"
            )
        # Each profile's prompt-control overrides must only TIGHTEN the Fortress
        # policy - a profile can never weaken or disable a mandatory control.
        for name, prof in self.guardrail_profiles.items():
            try:
                self.prompt_security.tightened_with(prof.prompt.controls)
            except PromptPolicyError as exc:
                raise ConfigError(
                    f"guardrail profile '{name}' prompt overrides are invalid: {exc}"
                ) from exc
            try:
                self.output_security.tightened_with(prof.output_guardrails.controls)
            except OutputPolicyError as exc:
                raise ConfigError(
                    f"guardrail profile '{name}' output overrides are invalid: {exc}"
                ) from exc

    def effective_prompt_policy(self, profile: GuardrailProfile) -> PromptSecurityPolicy:
        """The prompt policy for an agent on ``profile`` (global tightened by profile)."""
        return self.prompt_security.tightened_with(profile.prompt.controls)

    def effective_output_policy(self, profile: GuardrailProfile) -> OutputSecurityPolicy:
        """The output policy for an agent on ``profile`` (global tightened by profile)."""
        return self.output_security.tightened_with(profile.output_guardrails.controls)


def load_settings(settings_dir: Path | None = None) -> Settings:
    """Load the full settings bundle and run cross-reference validation.

    This is the single entry point the rest of the harness (and the CLI) uses.
    """
    settings_dir = settings_dir or SETTINGS_DIR
    settings = Settings(
        harness=load_harness_settings(settings_dir),
        matrix=load_interaction_matrix(settings_dir),
        guardrail_profiles=load_guardrail_profiles(settings_dir),
        prompt_security=load_prompt_policy(settings_dir),
        output_security=load_output_policy(settings_dir),
    )
    settings.validate_cross_references()
    return settings
