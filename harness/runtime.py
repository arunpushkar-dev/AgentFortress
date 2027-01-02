"""Agent runtime assembly - wires an FTE into a guarded, tool-using ReAct agent.

This is the top-level orchestrator that the CLI, the API, and the demos use. It
imports across the harness (config, fte, tools, loop, guardrails, observability)
but nothing under ``harness/`` imports it, so it introduces no cycles. It is the
one place that connects a portable FTE to the fortress's enforcement machinery.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from harness.config import Settings
from harness.context.builder import ContextBuilder, build_system_content
from harness.context.history import FullHistory, HistoryStrategy
from harness.context.sanitize import strip_untrusted
from harness.fte.registry import FTE
from harness.guardrails import GuardrailEngine, GuardrailProfile, SessionGuard
from harness.guardrails.output.engine import OutputGuard, OutputGuardEngine
from harness.guardrails.prompt.firewall import PromptFirewall
from harness.llm.base import LLMClient
from harness.loop.react import ReActAgent
from harness.memory.findings import FindingsStore
from harness.memory.manager import MemoryManager
from harness.memory.vector import VectorStore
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
    memory: MemoryManager | None = None
    observer: object | None = None
    firewall: object | None = None
    output_guard: object | None = None

    def run(self, task: str):
        # Fresh per-turn counters each task (rate/consumption caps are per turn).
        self.guard.tool_calls_this_turn = 0
        return self.agent.run(task)

    def consolidate(self) -> int:
        """Harness-owned memory write trigger (end-of-session consolidation)."""
        return self.memory.consolidate() if self.memory else 0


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
    roster: str | None = None,
    sandbox=None,
    memory: MemoryManager | None = None,
    web_search=None,
    broker=None,
    delegation_depth: int = 0,
    observer=None,
    session_id: str = "",
    output_channel: str = "user",
    conversation_history: list | None = None,
) -> RunnableAgent:
    """Assemble a guarded ReAct agent for an FTE using its guardrail profile.

    ``sandbox`` (a :class:`harness.environment.Sandbox`) is attached to the tool
    context so the ``bash`` tool can execute; if omitted, ``bash`` refuses to run
    (shell execution never happens in the control plane).
    """
    registry = registry or GLOBAL_REGISTRY
    profile = settings.guardrail_profiles[fte.guardrail_profile]

    engine = GuardrailEngine(ledger=ledger)
    # Human-authorized engagement targets feed the network-egress check's
    # ``scope-only`` mode (ASI04): outbound is allowed only to hosts a human has
    # admitted to scope via the Scope Authorization Gate.
    from harness.environment.scope import ScopeStore

    authorized_scopes = [a.target for a in ScopeStore().list()]
    # Thread the live session metrics (if an observer is present) into the guard so
    # LLM10 resource budgets (cost/token/wall-clock) are enforced from real usage.
    guard = SessionGuard(
        engine,
        profile,
        fte.manifest.tools.allow,
        actor=fte.role,
        metrics=getattr(observer, "metrics", None),
        authorized_scopes=authorized_scopes,
    )

    ctx = ToolContext(workspace=workspace)
    ctx.extras["role"] = fte.role
    if sandbox is not None:
        ctx.extras["sandbox"] = sandbox.bind(workspace)

    # Long-term memory: the harness owns the writer (ASI06). Auto-provision one
    # when the FTE declares long_term memory and the caller didn't supply it.
    if memory is None and fte.manifest.memory.long_term:
        memory = MemoryManager(
            FindingsStore(workspace / ".memory" / "findings.jsonl"),
            VectorStore(),
            profile.memory,
        )
    if memory is not None:
        ctx.extras["memory"] = memory
    if web_search is not None:
        ctx.extras["web_search"] = web_search
    # A2A: attach the broker + this agent's delegation depth so `delegate` works.
    if broker is not None:
        ctx.extras["broker"] = broker
        ctx.extras["delegation_depth"] = delegation_depth
    base_prompt = build_system_content(fte, knowledge=knowledge)
    if roster:
        # Inject the live team roster (e.g. for the Manager orchestrator) so the
        # agent knows exactly which peers exist and how to activate them.
        base_prompt = base_prompt + "\n\n" + roster

    # --- Prompt Firewall (Fortress-owned prompt governance) ------------------ #
    # The FTE declares; the Fortress enforces. The firewall validates the template
    # and FTE prompt config, enforces context boundaries + role separation at build
    # time, embeds + locks protected instructions, and runs before every model call.
    if not session_id and observer is not None:
        session_id = getattr(getattr(observer, "tracer", None), "trace", None)
        session_id = getattr(session_id, "trace_id", "") or ""
    prompt_policy = settings.effective_prompt_policy(profile)
    firewall = PromptFirewall(
        prompt_policy,
        profile,
        fte.role,
        fte.manifest.prompt,
        permitted_context=profile.prompt.permitted_context,
        ledger=ledger,
        session_id=session_id,
        fte_id=fte.folder_name,
    )
    # Build-phase enforcement: fails closed (raises PromptFirewallError) on, e.g.,
    # an unauthorized context variable in the template.
    base_prompt = firewall.build_system_prompt(base_prompt, fte.system_prompt_text())

    # --- Output Guard (Fortress-owned output governance) --------------------- #
    # Agent creates content; the Fortress governs release. The engine holds the
    # mandatory baseline (settings.output_security); the per-session guard carries
    # this FTE's additive output contract + the profile's tighten-only overrides,
    # and runs the release pipeline on every FINAL before it leaves the loop.
    output_engine = OutputGuardEngine(settings.output_security, ledger=ledger)
    output_guard = OutputGuard(
        output_engine,
        channel=output_channel,
        agent_id=fte.role,
        output_contract=fte.manifest.output_contract,
        profile_overrides=profile.output_guardrails.controls,
        session_id=session_id,
    )

    # Sanitise untrusted tool output when the profile asks for it (ASI01/LLM01).
    if profile.input.strip_untrusted_instructions:
        max_chars = profile.input.max_chars

        def obs_filter(text: str) -> str:
            return strip_untrusted(text, max_chars=max_chars).text

    else:
        obs_filter = None

    # Component 6: wrap the model client so every call is timed/metered/traced.
    if observer is not None:
        from harness.observability.observer import ObservedLLM

        llm = ObservedLLM(llm, observer)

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
        observer=observer,
        prompt_firewall=firewall,  # <- every model call passes through the Prompt Firewall
        output_guard=output_guard,  # <- every FINAL passes through the Output Guard before release
        budget_check=guard.budget_status,  # <- stop the loop if the LLM10 session budget is spent
        history=conversation_history,  # <- prior conversation turns so follow-ups keep context
    )
    return RunnableAgent(
        fte=fte,
        agent=agent,
        guard=guard,
        engine=engine,
        profile=profile,
        ctx=ctx,
        memory=memory,
        observer=observer,
        firewall=firewall,
        output_guard=output_guard,
    )


def build_broker(
    settings: Settings,
    registry,
    llm_for: Callable[[str], LLMClient],
    *,
    workspace: Path,
    ledger: AuditLedger | None = None,
    extra_cards: dict | None = None,
    extra_factory: Callable[[str, int], object] | None = None,
):
    """Wire an A2ABroker whose agent factory builds guarded agents per role.

    Delegated agents are constructed at depth+1 and share this broker + ledger,
    so nested delegation is itself matrix- and depth-capped. Kept here (the
    top-level orchestrator) so the a2a package never imports the runtime.

    ``extra_cards`` / ``extra_factory`` let the composition layer expose **non-FTE**
    callees (e.g. approved imported agents run in the sandbox) as delegatable peers:
    they are advertised as agent cards, and when a callee role is not an FTE the
    broker builds its runnable via ``extra_factory(role, depth)``. FTE roles always
    win on any name collision, and the matrix/depth/callable checks still apply.
    """
    from harness.a2a.broker import A2ABroker
    from harness.a2a.cards import card_from_fte

    cards = {f.role: card_from_fte(f) for f in registry.all()}
    for role, card in (extra_cards or {}).items():
        cards.setdefault(role, card)  # never shadow a real FTE
    profiles = {f.role: settings.guardrail_profiles[f.guardrail_profile] for f in registry.all()}
    engine = GuardrailEngine(ledger=ledger)

    holder: dict = {}

    def agent_factory(role: str, depth: int) -> object:
        fte = registry.by_role(role)
        if fte is None:
            if extra_factory is not None:
                peer = extra_factory(role, depth)
                if peer is not None:
                    return peer
            raise ValueError(f"no FTE for role '{role}'")
        return build_agent(
            fte,
            llm_for(role),
            settings,
            workspace=workspace,
            ledger=ledger,
            broker=holder.get("broker"),
            delegation_depth=depth,
            output_channel="a2a",  # a delegated agent's FINAL returns over A2A
        )

    broker = A2ABroker(cards, settings.matrix, engine, profiles, agent_factory, ledger=ledger)
    holder["broker"] = broker
    return broker
