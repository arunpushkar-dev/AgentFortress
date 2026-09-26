"""Component 1: the Loop (Phase 1 - the *bare* stateful loop).

A raw model is stateless: it forgets everything between calls. The loop is what
turns it into a stateful agent by carrying the full conversation forward. This
Phase-1 version is deliberately minimal - system prompt + running history, one
model call per turn. Phase 2 rebuilds it as a ReAct think->act->observe loop
with tools; Phase 4 swaps in a real context builder and history strategy.
"""

from __future__ import annotations

from harness.config import Settings
from harness.fte.registry import FTE
from harness.llm.base import LLMClient, Message


class LoopBudgetError(RuntimeError):
    """Raised when a session exceeds its model-call budget (LLM10, bounded consumption)."""


def build_system_message(fte: FTE) -> Message:
    """Assemble the FTE's system message: its intent + its system prompt.

    The intent is injected here (per the brief) so the agent - and later the
    goal-drift check (ASI01) - always has the single outcome it owns in view.
    """
    parts = [
        f"# Intent\n{fte.intent}",
        fte.system_prompt_text().strip(),
    ]
    parts.extend(fte.static_context())
    return Message(role="system", content="\n\n".join(p for p in parts if p))


class Session:
    """A stateful conversation with one FTE, backed by an :class:`LLMClient`."""

    def __init__(
        self,
        llm: LLMClient,
        system_message: Message,
        *,
        step_budget: int = 25,
    ) -> None:
        self.llm = llm
        self.step_budget = step_budget
        # The full-fidelity short-term memory: every message, in order.
        self.messages: list[Message] = [system_message]
        self.model_calls = 0

    def send(self, user_input: str) -> str:
        """Run one turn: append the user message, call the model, append the reply.

        Because the ENTIRE ``self.messages`` list is sent every call, the model
        sees the full history each turn - that is what makes the agent stateful.
        """
        if self.model_calls >= self.step_budget:
            raise LoopBudgetError(
                f"Session exceeded its step budget of {self.step_budget} model calls."
            )
        self.messages.append(Message(role="user", content=user_input))
        response = self.llm.chat(self.messages)
        self.model_calls += 1
        self.messages.append(Message(role="assistant", content=response.content))
        return response.content

    def transcript(self) -> list[Message]:
        """Return a copy of the full conversation so far."""
        return [Message(m.role, m.content) for m in self.messages]

    @property
    def history_without_system(self) -> list[Message]:
        return self.messages[1:]


def build_session(fte: FTE, llm: LLMClient, settings: Settings) -> Session:
    """Build a ready-to-run session for an FTE using the fortress step budget."""
    return Session(
        llm,
        build_system_message(fte),
        step_budget=settings.harness.loop.step_budget,
    )
