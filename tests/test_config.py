"""Unit tests for harness.config (Phase 0 settings loaders).

These prove the fortress fails LOUD and CLOSED on bad configuration, and loads
the shipped settings correctly. No network, no keys.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.config import (
    ConfigError,
    load_guardrail_profiles,
    load_harness_settings,
    load_interaction_matrix,
    load_settings,
)

# --------------------------------------------------------------------------- #
# Helpers to build a throwaway settings/ tree
# --------------------------------------------------------------------------- #

_MINIMAL_HARNESS = """
fortress:
  name: "TestFortress"
  default_guardrail_profile: "default"
  require_scope_authorization: true
backends:
  ollama:
    label: "Ollama"
    default_model: "llama3.1:8b"
    base_url: "http://localhost:11434/v1"
    api_key_env: null
loop:
  step_budget: 10
  delegation_depth_max: 2
observability:
  audit_ledger: ".harness/audit/ledger.jsonl"
  trace_dir: ".harness/traces"
"""

_PROFILE = 'name: "default"\ndescription: "strict default"\n'
_MATRIX = 'Lead: ["Recon"]\nRecon: []\n'


def _write_settings(root: Path, *, profile_name: str = "default") -> Path:
    settings = root / "settings"
    (settings / "guardrails").mkdir(parents=True)
    (settings / "harness.yaml").write_text(_MINIMAL_HARNESS, encoding="utf-8")
    (settings / "guardrails" / f"{profile_name}.yaml").write_text(
        f'name: "{profile_name}"\ndescription: "d"\n', encoding="utf-8"
    )
    (settings / "interaction_matrix.yaml").write_text(_MATRIX, encoding="utf-8")
    return settings


# --------------------------------------------------------------------------- #
# The shipped settings must load and validate.
# --------------------------------------------------------------------------- #


def test_shipped_settings_load():
    s = load_settings()  # uses the real settings/ dir
    assert s.harness.fortress.name == "AgentFortress"
    assert {"ollama", "openai", "kimi"} <= set(s.harness.backends)
    assert {"default", "read-only", "pentest-active"} <= set(s.guardrail_profiles)


def test_matrix_default_deny():
    s = load_settings()
    assert s.matrix.may_call("Manager", "AnyAgent") is True  # Manager wildcard
    assert s.matrix.may_call("Reporter", "Recon") is False  # default deny (no such entry)
    assert s.matrix.may_call("Ghost", "Recon") is False  # unknown caller


def test_backend_key_resolution(monkeypatch):
    s = load_settings()
    ollama = s.harness.backends["ollama"]
    assert ollama.requires_key is False
    assert ollama.key_present() is True  # keyless backend is always "present"

    openai = s.harness.backends["openai"]
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert openai.key_present() is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert openai.key_present() is True
    assert openai.api_key() == "sk-test"


# --------------------------------------------------------------------------- #
# Fail-loud on bad config
# --------------------------------------------------------------------------- #


def test_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_harness_settings(tmp_path / "settings")


def test_unknown_key_rejected(tmp_path):
    settings = tmp_path / "settings"
    settings.mkdir()
    (settings / "harness.yaml").write_text(
        _MINIMAL_HARNESS + "\nbogus_top_level: 1\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="validation"):
        load_harness_settings(settings)


def test_profile_name_must_match_filename(tmp_path):
    settings = tmp_path / "settings"
    (settings / "guardrails").mkdir(parents=True)
    (settings / "guardrails" / "read-only.yaml").write_text(
        'name: "typo"\ndescription: "x"\n', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="does not match filename"):
        load_guardrail_profiles(settings)


def test_cross_reference_default_profile_must_exist(tmp_path):
    settings = _write_settings(tmp_path, profile_name="something-else")
    # harness.yaml points default_guardrail_profile at "default", which no longer exists.
    with pytest.raises(ConfigError, match="default_guardrail_profile"):
        load_settings(settings)


def test_matrix_bad_shape_rejected(tmp_path):
    settings = tmp_path / "settings"
    settings.mkdir()
    (settings / "interaction_matrix.yaml").write_text('Lead: "not-a-list"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="must be a list"):
        load_interaction_matrix(settings)


def test_full_bundle_on_throwaway_tree(tmp_path):
    settings = _write_settings(tmp_path)
    s = load_settings(settings)
    assert s.harness.fortress.name == "TestFortress"
    assert s.harness.loop.step_budget == 10
