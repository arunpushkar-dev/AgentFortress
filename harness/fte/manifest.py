"""AI FTE manifest - the typed contract for ``ftes/<name>/agent.yaml``.

Mirrors the template in the master brief section 6.2 exactly. An AI FTE is a
single, self-contained, PORTABLE folder; this loader is what the fortress uses
to read one in and validate it. Nothing here is tenant-specific.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.fte.output_contract import OutputContract
from harness.fte.prompt_config import PromptConfig

API_VERSION = "agentfortress/v1"
KIND = "AIFTE"


class ManifestError(RuntimeError):
    """Raised when an agent.yaml is missing, malformed, or fails validation."""


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    icon: str = "🧩"
    icon_svg: str | None = None
    version: str = "0.1.0"
    author: str = "unknown"
    description: str = ""


class ContextSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system_prompt: str = "system_prompt.md"
    static_files: list[str] = Field(default_factory=list)


class BackendSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suggested: str = "ollama"


class ToolsSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allow: list[str] = Field(default_factory=list)


class GuardrailsSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: str
    overrides: dict[str, Any] = Field(default_factory=dict)


class CollaborationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    callable_by_peers: bool = True
    may_call: list[str] = Field(default_factory=list)


class MemorySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    long_term: bool = False
    write_triggers: list[str] = Field(default_factory=list)


class ResourcesSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tokens_per_session: int = Field(default=200000, gt=0)
    max_wall_clock_seconds: int = Field(default=900, gt=0)


class FTEManifest(BaseModel):
    """The full, validated agent contract."""

    # populate_by_name lets us accept the YAML key "apiVersion" while using a
    # pythonic attribute name internally.
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    api_version: str = Field(alias="apiVersion")
    kind: str
    identity: Identity
    intent: str
    context: ContextSpec = Field(default_factory=ContextSpec)
    backend: BackendSpec = Field(default_factory=BackendSpec)
    tools: ToolsSpec = Field(default_factory=ToolsSpec)
    guardrails: GuardrailsSpec
    collaboration: CollaborationSpec = Field(default_factory=CollaborationSpec)
    memory: MemorySpec = Field(default_factory=MemorySpec)
    resources: ResourcesSpec = Field(default_factory=ResourcesSpec)
    # FTE-owned prompt declarations (optional; secure defaults when absent).
    prompt: PromptConfig = Field(default_factory=PromptConfig)
    # FTE-owned output contract (optional; additive constraints only - the Fortress
    # owns output-security enforcement and an FTE can never weaken it).
    output_contract: OutputContract = Field(default_factory=OutputContract)


def load_manifest(folder: Path) -> FTEManifest:
    """Load + validate ``<folder>/agent.yaml`` into an :class:`FTEManifest`."""
    manifest_path = folder / "agent.yaml"
    if not manifest_path.exists():
        raise ManifestError(f"No agent.yaml in {folder}")
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ManifestError(f"Invalid YAML in {manifest_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ManifestError(f"{manifest_path}: expected a mapping at the top level")

    try:
        manifest = FTEManifest.model_validate(raw)
    except ValidationError as exc:
        raise ManifestError(f"{manifest_path} failed validation:\n{exc}") from exc

    # apiVersion/kind gate: refuse manifests we don't understand (supply chain, ASI04).
    if manifest.api_version != API_VERSION:
        raise ManifestError(
            f"{manifest_path}: unsupported apiVersion '{manifest.api_version}' "
            f"(expected '{API_VERSION}')"
        )
    if manifest.kind != KIND:
        raise ManifestError(
            f"{manifest_path}: unsupported kind '{manifest.kind}' (expected '{KIND}')"
        )
    return manifest
