"""Agent runtime assembly - wires an FTE into a guarded, tool-using ReAct agent.

This is the top-level orchestrator that the CLI, the API, and the demos use. It
imports across the harness (config, fte, tools, loop, guardrails, observability)
but nothing under ``harness/`` imports it, so it introduces no cycles. It is the
one place that connects a portable FTE to the fortress's enforcement machinery.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from harness.config import Settings
from harness.context.builder import ContextBuilder, build_system_content
from harness.context.history import FullHistory, HistoryStrategy
from harness.context.sanitize import strip_untrusted
from harness.fte.registry import FTE
from harness.guardrails import GuardrailEngine, GuardrailProfile, SessionGuard
from harness.llm.base import LLMClient
from harness.loop.react import ReActAgent
from harness.observability.audit import AuditLedger
from harness.tools import GLOBAL_REGISTRY
from harness.tools.base import ToolContext
from harness.tools.registry import ToolRegistry


@dataclass
class RunnableAgent:
    """An FTE ready to run, plus the enforcement objects it is bound to."""

    fte: FTE
    agent: ReActAgent
    guard: SessionGuard
    engine: GuardrailEngine
    profile: GuardrailProfile
    ctx: ToolContext

    def run(self, task: str):
        # Fresh per-turn counters each task (rate/consumption caps are per turn).
        self.guard.tool_calls_this_turn = 0
        return self.agent.run(task)


def build_agent(
    fte: FTE,
    llm: LLMClient,
    settings: Settings,
    *,
    workspace: Path,
    ledger: AuditLedger | None = None,
    registry: ToolRegistry | None = None,
    history: HistoryStrategy | None = None,
    knowledge: list[str] | None = None,
    sandbox=None,
) -> RunnableAgent:
    """Assemble a guarded ReAct agent for an FTE using its guardrail profile.

    ``sandbox`` (a :class:`harness.environment.Sandbox`) is attached to the tool
    context so the ``bash`` tool can execute; if omitted, ``bash`` refuses to run
    (shell execution never happens in the control plane).
    """
    registry = registry or GLOBAL_REGISTRY
    profile = settings.guardrail_profiles[fte.guardrail_profile]

    engine = GuardrailEngine(ledger=ledger)
    guard = SessionGuard(engine, profile, fte.manifest.tools.allow, actor=fte.role)

    ctx = ToolContext(workspace=workspace)
    if sandbox is not None:
        ctx.extras["sandbox"] = sandbox.bind(workspace)
    base_prompt = build_system_content(fte, knowledge=knowledge)

    # Sanitise untrusted tool output when the profile asks for it (ASI01/LLM01).
    if profile.input.strip_untrusted_instructions:
        max_chars = profile.input.max_chars

        def obs_filter(text: str) -> str:
            return strip_untrusted(text, max_chars=max_chars).text

    else:
        obs_filter = None

    agent = ReActAgent(
        llm,
        registry,
        ctx,
        base_system_prompt=base_prompt,
        tool_grants=fte.manifest.tools.allow,
        step_budget=settings.harness.loop.step_budget,
        gate=guard.gate,  # <- every tool call now passes through the guardrail engine
        context=ContextBuilder(history=history or FullHistory()),
        observation_filter=obs_filter,
    )
    return RunnableAgent(fte=fte, agent=agent, guard=guard, engine=engine, profile=profile, ctx=ctx)
