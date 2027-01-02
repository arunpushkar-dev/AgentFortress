"""Execution adapters — per-framework functionality-preservation (IMP-011). Offline.

Detection says *what* an imported agent is; the execution adapter says *how to run
it* preserving behaviour. These tests pin the launch plan per framework (without any
Docker): prompt frameworks load the RIGHT instruction/skill files, executable agents
stay executable, and adding a framework is a drop-in (the registry is consulted, not
hardcoded).
"""

from __future__ import annotations

from harness.onboarding import docker_gen
from harness.onboarding.execution import (
    DEFAULT_EXECUTION_ADAPTERS,
    ExecutionKind,
    container_instruction_globs,
    execution_profile,
)


def _analysis(framework: str = "", language: str = "") -> dict:
    return {
        "framework": {"framework": framework},
        "runtime": {"primary_language": language},
    }


# --------------------------------------------------------------------------- #
# prompt vs executable classification
# --------------------------------------------------------------------------- #
def test_prompt_frameworks_are_prompt_kind():
    for fw in ("claude_code", "codex", "antigravity"):
        p = execution_profile(_analysis(framework=fw))
        assert p.kind is ExecutionKind.PROMPT, fw
        assert p.is_prompt and p.instruction_globs


def test_runtime_alias_classifies_even_without_framework():
    # A prompt agent may surface only via its synthetic runtime language.
    for lang in ("claude-code", "codex", "antigravity"):
        assert execution_profile(_analysis(language=lang)).kind is ExecutionKind.PROMPT


def test_executable_languages_stay_executable():
    for lang in ("python", "javascript", "typescript"):
        p = execution_profile(_analysis(framework="langgraph", language=lang))
        assert p.kind is ExecutionKind.EXECUTABLE
        assert not p.is_prompt
        assert p.language == lang


def test_unknown_agent_defaults_to_prompt_so_it_can_run():
    # No framework, no runnable language → still drivable as a generic prompt agent.
    p = execution_profile(_analysis())
    assert p.kind is ExecutionKind.PROMPT
    assert p.instruction_globs  # has a sensible default set


# --------------------------------------------------------------------------- #
# functionality preservation: the RIGHT files compose each system prompt
# --------------------------------------------------------------------------- #
def test_antigravity_profile_loads_its_skills_not_just_top_level():
    # The whole point: Antigravity behaviour lives in .agents/skills/**/SKILL.md.
    p = execution_profile(_analysis(framework="antigravity"))
    assert any("SKILL.md" in g and ".agents" in g for g in p.instruction_globs)
    assert "AGENTS.md" in p.instruction_globs


def test_claude_code_profile_loads_agents_dir():
    p = execution_profile(_analysis(framework="claude_code"))
    assert any(".claude/agents" in g for g in p.instruction_globs)


def test_container_globs_are_mapped_onto_mount():
    p = execution_profile(_analysis(framework="antigravity"))
    globs = container_instruction_globs(p, mount="/agent")
    assert globs and all(g.startswith("/agent/") for g in globs)
    assert any(g.endswith(".agents/skills/**/SKILL.md") for g in globs)
    # executable agents expose no instruction globs
    assert container_instruction_globs(execution_profile(_analysis(language="python"))) == []


# --------------------------------------------------------------------------- #
# docker_gen now consults the registry (the fix + regression guard)
# --------------------------------------------------------------------------- #
def test_docker_gen_treats_antigravity_as_prompt_based():
    a = _analysis(framework="antigravity", language="antigravity")
    assert docker_gen.is_prompt_based(a) is True  # the IMP-011 fix
    # the generated Dockerfile is the prompt-driver image, not the generic fallback
    df = docker_gen.generate_dockerfile(a)
    assert "driver.py" in df


def test_docker_gen_keeps_existing_classification():
    assert docker_gen.is_prompt_based(_analysis(framework="claude_code")) is True
    assert docker_gen.is_prompt_based(_analysis(framework="codex")) is True
    # a plain runnable python agent is NOT prompt-based (no regression)
    assert docker_gen.is_prompt_based(_analysis(framework="langgraph", language="python")) is False


def test_adapters_are_a_dropin_registry():
    # Each registered adapter yields a coherent profile; the registry is the single
    # extension point (adding a framework appends here, nothing else changes).
    names = {ad.framework for ad in DEFAULT_EXECUTION_ADAPTERS}
    assert {"claude_code", "codex", "antigravity"} <= names
    for ad in DEFAULT_EXECUTION_ADAPTERS:
        prof = ad.profile()
        assert prof.kind in (ExecutionKind.PROMPT, ExecutionKind.EXECUTABLE)
        if prof.is_prompt:
            assert prof.instruction_globs
