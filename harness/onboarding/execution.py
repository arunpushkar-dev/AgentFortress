"""Execution adapters — how to LAUNCH an imported agent so its functionality is
preserved, per framework, without ever modifying the imported source.

Detection (the analyzers) answers *what* an imported agent is; this module answers
*how to run it* while the Fortress governs it from the outside. The two are kept
apart on purpose: analysis produces findings, execution turns a finding into a
launch plan.

Two launch shapes (`ExecutionKind`):

  * **prompt** agents (Claude Code / Codex / Google Antigravity) are *instructions +
    tools*, not a runnable program. They are driven by an LLM: the Fortress reads the
    agent's OWN instruction/skill files from the mounted (read-only) source and drives
    its configured model. Which files constitute the agent's system prompt differs per
    framework — that per-framework knowledge lives here, in the framework's
    :class:`ExecutionProfile.instruction_globs`.
  * **executable** agents (LangGraph / LangChain / CrewAI / … / any python/node
    program) run their OWN entrypoint with their source mounted read-only.

**Drop-in, no `harness/` internals change (PROTOCOL §16a — Platform & Framework
Independence):** to teach the Fortress how a new framework launches, append an
:class:`ExecutionAdapter` to :data:`DEFAULT_EXECUTION_ADAPTERS` — exactly the same
drop-in move as adding an analyzer to ``default_analyzers()`` or a check to
``DEFAULT_CHECKS``. Nothing else changes: ``docker_gen`` and the runner consult the
registry, they do not hardcode framework strings.

Everything here is pure and offline — it reads the stored analysis dict and returns
a plan; it never executes the imported agent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class ExecutionKind(StrEnum):
    """How an imported agent is launched under governance."""

    PROMPT = "prompt"  # instructions + tools, driven by an LLM
    EXECUTABLE = "executable"  # a runnable program with its own entrypoint


@dataclass(frozen=True)
class ExecutionProfile:
    """The launch plan for one agent: *how* the Fortress runs it, preserving its
    intended behaviour while governing it from the outside."""

    kind: ExecutionKind
    framework: str
    # For PROMPT agents: source-relative glob patterns whose text, concatenated in
    # order, composes the agent's system prompt. This is the per-framework
    # functionality-preservation knowledge — e.g. Antigravity's behaviour lives in
    # its ``.agents/skills/**/SKILL.md`` skills, which a Claude Code profile would miss.
    instruction_globs: tuple[str, ...] = ()
    # For EXECUTABLE agents: the language family used to pick a base image.
    language: str = ""

    @property
    def is_prompt(self) -> bool:
        return self.kind is ExecutionKind.PROMPT


@dataclass(frozen=True)
class ExecutionAdapter:
    """Binds a framework (and the runtime language it surfaces as) to its launch
    plan. Matching is by framework name first, then by runtime ``primary_language``
    (prompt frameworks surface a synthetic language, e.g. ``claude-code``)."""

    framework: str
    kind: ExecutionKind
    instruction_globs: tuple[str, ...] = ()
    runtime_aliases: tuple[str, ...] = field(default_factory=tuple)

    def matches_framework(self, framework: str) -> bool:
        fw = (framework or "").strip().lower()
        return bool(fw) and fw == self.framework.lower()

    def matches_runtime(self, runtime_language: str) -> bool:
        rt = (runtime_language or "").strip().lower()
        return bool(rt) and rt in {a.lower() for a in self.runtime_aliases}

    def profile(self) -> ExecutionProfile:
        return ExecutionProfile(
            kind=self.kind,
            framework=self.framework,
            instruction_globs=self.instruction_globs,
        )


# --------------------------------------------------------------------------- #
# The registry. Append a new framework's adapter here — nothing else changes.
# Instruction globs are source-relative; the runner maps them onto the read-only
# mount (see `container_instruction_globs`). Order within a profile is priority.
# --------------------------------------------------------------------------- #
#
# Shared fallbacks every prompt agent benefits from (top-level instruction files
# the cross-tool standards converge on). Kept last so framework-specific files win.
_COMMON_PROMPT_TAIL: tuple[str, ...] = ("CLAUDE.md", "AGENTS.md", "README.md")

DEFAULT_EXECUTION_ADAPTERS: tuple[ExecutionAdapter, ...] = (
    ExecutionAdapter(
        framework="claude_code",
        kind=ExecutionKind.PROMPT,
        instruction_globs=(
            ".claude/agents/*.md",
            ".claude/agents/*.markdown",
            ".claude/skills/**/SKILL.md",
            *_COMMON_PROMPT_TAIL,
        ),
        runtime_aliases=("claude-code", "claude_code"),
    ),
    ExecutionAdapter(
        framework="codex",
        kind=ExecutionKind.PROMPT,
        instruction_globs=(
            ".codex/**/*.md",
            *_COMMON_PROMPT_TAIL,
        ),
        runtime_aliases=("codex",),
    ),
    ExecutionAdapter(
        framework="antigravity",
        kind=ExecutionKind.PROMPT,
        # Antigravity's behaviour lives in AGENTS.md AND its .agents/skills/**/SKILL.md
        # skills (and .agents/rules). Loading only the top-level files — as the other
        # prompt profiles do — would silently drop its skills and degrade functionality.
        instruction_globs=(
            "AGENTS.md",
            ".agents/skills/**/SKILL.md",
            ".agents/rules/**/*.md",
            ".agents/**/*.md",
            "README.md",
        ),
        runtime_aliases=("antigravity",),
    ),
)

# Language families we can build a base image for as EXECUTABLE agents.
_EXECUTABLE_LANGUAGES = frozenset({"python", "javascript", "typescript", "node"})

# A last-resort prompt profile for an agent that looks prompt-based (no runnable
# program detected) but matches no registered framework adapter.
_GENERIC_PROMPT_GLOBS: tuple[str, ...] = _COMMON_PROMPT_TAIL


def _framework_name(analysis: dict) -> str:
    fw = analysis.get("framework")
    return str((fw or {}).get("framework") or "") if isinstance(fw, dict) else ""


def _runtime_language(analysis: dict) -> str:
    rt = analysis.get("runtime")
    return str((rt or {}).get("primary_language") or "") if isinstance(rt, dict) else ""


def execution_profile(
    analysis: dict,
    adapters: tuple[ExecutionAdapter, ...] | None = None,
) -> ExecutionProfile:
    """Return the launch plan for an imported agent from its stored analysis dict.

    Resolution order: a registered framework adapter wins; otherwise a runnable
    language (python/node/…) is EXECUTABLE; otherwise the agent is treated as a
    generic PROMPT agent (instructions + tools) so it can still be driven. Pure and
    deterministic — never executes the agent.
    """
    adapters = adapters if adapters is not None else DEFAULT_EXECUTION_ADAPTERS
    framework = _framework_name(analysis)
    language = _runtime_language(analysis)

    # Framework is the authoritative signal (merged by highest confidence), so a
    # framework-name match always wins over a runtime-alias match — otherwise an
    # agent whose runtime language happens to alias another framework (e.g. a codex
    # signal from a shared AGENTS.md) could be mis-launched.
    for adapter in adapters:
        if adapter.matches_framework(framework):
            return adapter.profile()
    for adapter in adapters:
        if adapter.matches_runtime(language):
            return adapter.profile()

    lang = language.strip().lower()
    if lang in _EXECUTABLE_LANGUAGES:
        return ExecutionProfile(
            kind=ExecutionKind.EXECUTABLE,
            framework=framework,
            language=lang,
        )
    # Unknown/empty runtime and no framework adapter: drive it as a prompt agent
    # rather than leave it unrunnable (functionality-preserving default).
    return ExecutionProfile(
        kind=ExecutionKind.PROMPT,
        framework=framework,
        instruction_globs=_GENERIC_PROMPT_GLOBS,
    )


def container_instruction_globs(profile: ExecutionProfile, mount: str = "/agent") -> list[str]:
    """Map a prompt profile's source-relative instruction globs onto the read-only
    mount path used inside the agent's container. Returns [] for executable agents."""
    if not profile.is_prompt:
        return []
    base = mount.rstrip("/")
    return [f"{base}/{g.lstrip('/')}" for g in profile.instruction_globs]
