"""AI FTE manifest + registry + state tests - Phase 1."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.config import REPO_ROOT, load_settings
from harness.fte import (
    FTERegistry,
    FTEState,
    ManifestError,
    load_fte_state,
    load_manifest,
    save_fte_state,
)

TEMPLATE = REPO_ROOT / "ftes" / "_template"

_AGENT_YAML = """\
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity:
  role: "{role}"
  icon: "🧪"
  description: "probe"
intent: "Probe things."
context:
  system_prompt: "system_prompt.md"
guardrails:
  profile: "{profile}"
tools:
  allow: ["read"]
backend:
  suggested: "{backend}"
"""


def _make_fte_dir(root: Path, folder: str, *, role="Probe", profile="read-only", backend="ollama"):
    d = root / folder
    d.mkdir(parents=True)
    (d / "agent.yaml").write_text(
        _AGENT_YAML.format(role=role, profile=profile, backend=backend), encoding="utf-8"
    )
    (d / "system_prompt.md").write_text("# You are a probe.\n", encoding="utf-8")
    return d


# --- manifest -------------------------------------------------------------- #


def test_load_template_manifest():
    m = load_manifest(TEMPLATE)
    assert m.identity.role == "Template"
    assert m.guardrails.profile == "read-only"
    assert m.api_version == "agentfortress/v1"


def test_bad_apiversion_rejected(tmp_path):
    d = _make_fte_dir(tmp_path, "x")
    (d / "agent.yaml").write_text(
        _AGENT_YAML.format(role="X", profile="read-only", backend="ollama").replace(
            "agentfortress/v1", "agentfortress/v999"
        ),
        encoding="utf-8",
    )
    with pytest.raises(ManifestError, match="unsupported apiVersion"):
        load_manifest(d)


def test_unknown_manifest_field_rejected(tmp_path):
    d = _make_fte_dir(tmp_path, "x")
    (d / "agent.yaml").write_text(
        _AGENT_YAML.format(role="X", profile="read-only", backend="ollama") + "bogus: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(ManifestError, match="validation"):
        load_manifest(d)


# --- registry -------------------------------------------------------------- #


def test_registry_discovers_template():
    reg = FTERegistry.discover(load_settings())
    assert "_template" in {f.folder_name for f in reg.all()}
    assert reg.by_role("Template") is not None


def test_registry_rejects_unknown_profile(tmp_path):
    _make_fte_dir(tmp_path, "bad", role="Bad", profile="no-such-profile")
    with pytest.raises(ManifestError, match="not defined in settings/guardrails"):
        FTERegistry.discover(load_settings(), ftes_dir=tmp_path)


def test_registry_rejects_duplicate_roles(tmp_path):
    _make_fte_dir(tmp_path, "a", role="Twin")
    _make_fte_dir(tmp_path, "b", role="Twin")
    with pytest.raises(ManifestError, match="Duplicate FTE role"):
        FTERegistry.discover(load_settings(), ftes_dir=tmp_path)


# --- state + backend resolution ------------------------------------------- #


def test_state_roundtrip(tmp_path):
    save_fte_state("probe", FTEState(backend="ollama", model="x"), state_dir_override=tmp_path)
    loaded = load_fte_state("probe", state_dir_override=tmp_path)
    assert loaded == FTEState(backend="ollama", model="x")
    assert load_fte_state("missing", state_dir_override=tmp_path) is None


def test_resolve_backend_prefers_persisted_state(tmp_path):
    settings = load_settings()
    reg = FTERegistry.discover(settings, ftes_dir=_make_fte_dir(tmp_path, "p").parent)
    fte = reg.get("p")

    # No persisted state -> the manifest's suggestion + that backend's default model.
    state_dir = tmp_path / "state"
    assert fte.resolve_backend(settings, state_dir) == ("ollama", "llama3.1:8b")

    # Persist a choice -> it wins.
    save_fte_state("p", FTEState(backend="openai", model="gpt-4o"), state_dir_override=state_dir)
    assert fte.resolve_backend(settings, state_dir) == ("openai", "gpt-4o")
    assert fte.is_configured(state_dir) is True
