"""Component 1, rebuilt as a ReAct loop (Phase 2): think -> act -> observe.

The model reasons, optionally calls a tool, observes the structured result, and
repeats until it produces a final answer or hits the step budget. The protocol
is plain text (an ``ACTION:`` / ``FINAL:`` convention) rather than a provider's
native tool-calling, so the identical loop drives OpenAI, Kimi and Ollama.

Tool access is gated: every call passes through a ``gate`` callback before it
runs. In Phase 2 the gate is a simple per-FTE allow-list; Phase 3 swaps in the
guardrail engine so a denied tool never executes and is audit-logged.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from harness.context.builder import ContextBuilder
from harness.llm.base import LLMClient, Message
from harness.tools.base import ToolContext
from harness.tools.registry import ToolRegistry

# gate(tool_name, args) -> (allowed, reason)
Gate = Callable[[str, dict[str, Any]], tuple[bool, str]]

# A bare "I'll do it later / let's begin" final from a weak model is a non-answer:
# the loop has no "later". Detect it (short, promise-shaped, no action taken) and
# re-prompt the model to act. Bounded by _MAX_NUDGES so it can never loop forever.
_MAX_NUDGES = 2
_DEFERRAL_RE = re.compile(
    r"\b(i\s?will|i'?ll|i am going to|i'?m going to|let me|let'?s\s+(begin|start|get started|do|"
    r"proceed)|hold on|one moment|please wait|stand by|give me a moment|working on it|"
    r"i'?ll now|i will now)\b",
    re.I,
)


def _is_deferral(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) > 500 or "ACTION" in t:
        return False
    return bool(_DEFERRAL_RE.search(t))


# observation_filter(text) -> sanitised text (untrusted tool output; ASI01/LLM01)
ObservationFilter = Callable[[str], str]


@dataclass
class ToolCallRecord:
    tool: str
    args: dict[str, Any]
    allowed: bool
    observation: str


@dataclass
class ReActResult:
    final: str
    steps: int
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    stopped_reason: str = "final"  # "final" | "budget"


def parse_step(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse a model turn into either an action dict or a final answer string."""
    stripped = text.strip()
    if "ACTION:" in stripped:
        after = stripped.split("ACTION:", 1)[1].strip()
        after = _strip_fences(after)
        # Take from the first '{' to its matching '}' so trailing prose is ignored.
        blob = _first_json_object(after)
        if blob is not None:
            try:
                action = json.loads(blob)
            except json.JSONDecodeError:
                action = None
            if isinstance(action, dict) and "tool" in action:
                action.setdefault("args", {})
                return action, None
    if "FINAL:" in stripped:
        return None, stripped.split("FINAL:", 1)[1].strip()
    # Graceful fallback: no markers -> treat the whole reply as the final answer.
    return None, stripped


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.endswith("```"):
            text = text[:-3]
    return text.strip()


def _first_json_object(text: str) -> str | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _default_gate(allow: list[str]) -> Gate:
    allowed = set(allow)

    def gate(tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
        if tool_name in allowed:
            return True, ""
        return False, f"tool '{tool_name}' is not in this FTE's grant list"

    return gate


def build_tool_docs(registry: ToolRegistry, allow: list[str]) -> str:
    """Render the granted tools as a compact, model-readable list."""
    lines = []
    for name in allow:
        if not registry.has(name):
            continue
        schema = registry.get(name).json_schema()
        params = ", ".join(schema["parameters"]["properties"].keys())
        lines.append(f"- {name}({params}): {schema['description']}")
    return "\n".join(lines) if lines else "(no tools granted)"


PROTOCOL = (
    "\n\n# Tools & protocol\n"
    "You may use tools. To call one, reply with a single line:\n"
    'ACTION: {"tool": "<name>", "args": {<arguments>}}\n'
    "You will then receive a line beginning OBSERVATION: with the result.\n"
    "When you are done, reply with:\n"
    "FINAL: <your answer>\n"
    "Only call tools from this list:\n"
)


class ReActAgent:
    """Runs the think->act->observe loop for one task."""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        ctx: ToolContext,
        *,
        base_system_prompt: str,
        tool_grants: list[str],
        step_budget: int = 25,
        gate: Gate | None = None,
        context: ContextBuilder | None = None,
        observation_filter: ObservationFilter | None = None,
        observer=None,
        prompt_firewall=None,
        output_guard=None,
        budget_check: Callable[[], tuple[bool, str]] | None = None,
        history: list[Message] | None = None,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.ctx = ctx
        self.tool_grants = tool_grants
        self.step_budget = step_budget
        self.gate = gate or _default_gate(tool_grants)
        # Component 3 decides what history to actually send each call.
        self.context = context or ContextBuilder()
        # Untrusted tool output is sanitised before it enters the context.
        self.observation_filter = observation_filter or (lambda t: t)
        # Optional Component-6 observer (records tool spans/metrics).
        self.observer = observer
        # The Fortress Prompt Firewall runs before every model call (set by runtime).
        self.prompt_firewall = prompt_firewall
        # The Fortress Output Guard governs the final output before it is released.
        self.output_guard = output_guard
        # LLM10: a session resource-budget probe, checked before every model call so
        # a runaway is stopped even if it never calls a tool. None = no budget stop.
        self.budget_check = budget_check
        system = base_system_prompt + PROTOCOL + build_tool_docs(registry, tool_grants)
        self.messages: list[Message] = [Message("system", system)]
        # Prior conversation turns (user<->assistant) so follow-ups keep context.
        if history:
            self.messages.extend(history)

    def run(self, task: str) -> ReActResult:
        """Run to completion and return the aggregated result (built on run_iter)."""
        calls: list[ToolCallRecord] = []
        final = "(stopped: step budget exhausted)"
        stopped = "budget"
        steps = 0
        for event in self.run_iter(task):
            steps = event.get("step", steps)
            if event["type"] == "tool":
                calls.append(event["record"])
            elif event["type"] == "final":
                final = event["content"]
                stopped = event.get("stopped_reason", "final")
        return ReActResult(final=final, steps=steps, tool_calls=calls, stopped_reason=stopped)

    def run_iter(self, task: str):
        """Stream the think->act->observe loop as events (for live transcripts).

        Yields dicts: {"type": "assistant"|"tool"|"final", ...}. ``run`` consumes
        this; the API SSE endpoint forwards each event to the browser.
        """
        import time as _time

        self.messages.append(Message("user", task))
        evidence: list[str] = []  # tool observations available as evidence for the output guard
        provenance: set[str] = set()
        tools_used = 0  # whether the agent has actually done anything this turn
        nudges = 0  # anti-deferral re-prompts given (bounded)

        for step in range(1, self.step_budget + 1):
            # LLM10 budget stop: if the session's cost/token/wall-clock budget is
            # exhausted, end the turn BEFORE another (costly) model call. The gate
            # already audits budget denials on tool calls; this halts model-call
            # runaway too. Fail-safe: a probe error never blocks the loop.
            if self.budget_check is not None:
                try:
                    exhausted, why = self.budget_check()
                except Exception:  # noqa: BLE001 — a budget-probe error must not stall the loop
                    exhausted, why = False, ""
                if exhausted:
                    yield {
                        "type": "final",
                        "step": step,
                        "content": f"(stopped: session resource budget exhausted — {why})",
                        "stopped_reason": "resource_budget",
                    }
                    return

            # Fortress Prompt Firewall: evaluate the prompt BEFORE every model call.
            # A denied/needs-approval prompt is never sent to the model (fail-closed).
            if self.prompt_firewall is not None:
                fw = self.prompt_firewall.inspect_turn(self.messages)
                if not fw.allowed:
                    yield {
                        "type": "final",
                        "step": step,
                        "content": f"(prompt firewall: {fw.decision} - {fw.reason})",
                        "stopped_reason": f"prompt_firewall_{fw.decision}",
                    }
                    return
            response = self.llm.chat(self.context.assemble(self.messages))
            self.messages.append(Message("assistant", response.content))
            yield {"type": "assistant", "step": step, "content": response.content}
            action, final = parse_step(response.content)

            if final is not None:
                # Anti-deferral: a weak model sometimes ends the turn with a bare
                # promise ("I'll research this… let's begin") having done nothing.
                # There is no "later" — re-prompt it to act now, instead of
                # finalising a non-answer. Bounded so it can never loop forever.
                if tools_used == 0 and nudges < _MAX_NUDGES and _is_deferral(final):
                    nudges += 1
                    self.messages.append(
                        Message(
                            "user",
                            "You cannot defer or continue later — this is your ONLY turn. "
                            "Do the work NOW in this reply: if a specialist agent fits the "
                            "task, call it with an ACTION delegate; otherwise produce the "
                            "complete answer yourself. Do not reply with a promise to do it.",
                        )
                    )
                    continue
                yield self._finalize(final, step, "final", evidence, provenance)
                return

            assert action is not None
            tools_used += 1  # the agent is acting, not just promising
            name = str(action.get("tool"))
            args = action.get("args") or {}
            if not isinstance(args, dict):
                args = {}

            allowed, reason = self.gate(name, args)
            t0 = _time.perf_counter()
            ok = False
            if not allowed:
                # Denied: the tool NEVER executes. The model is told why.
                obs = f"DENIED: {reason}"
                record = ToolCallRecord(name, args, allowed=False, observation=obs)
            else:
                result = self.registry.execute(name, args, self.ctx)
                ok = result.ok
                # Tool output is UNTRUSTED content -> sanitise before it enters context.
                obs = self.observation_filter(result.observation())
                record = ToolCallRecord(name, args, allowed=True, observation=obs)

            if allowed and ok:
                evidence.append(obs)
                provenance.add(name)
            if self.observer is not None:
                self.observer.record_tool_call(name, allowed, _time.perf_counter() - t0, ok)
            self.messages.append(Message("user", f"OBSERVATION: {obs}"))
            yield {
                "type": "tool",
                "step": step,
                "tool": name,
                "args": args,  # lets a live transcript show e.g. who was delegated what
                "allowed": allowed,
                "observation": obs,
                "record": record,
            }

        yield self._finalize(
            "(stopped: step budget exhausted)", self.step_budget, "budget", evidence, provenance
        )

    def _finalize(self, content, step, base_reason, evidence, provenance) -> dict:
        """Release the final output ONLY through the Fortress Output Guard."""
        if self.output_guard is None:
            return {
                "type": "final",
                "step": step,
                "content": content,
                "stopped_reason": base_reason,
            }
        decision = self.output_guard.review(
            content, evidence="\n".join(evidence), provenance_ids=provenance
        )
        reason = base_reason if decision.allowed else f"output_{decision.effect}"
        return {
            "type": "final",
            "step": step,
            "content": decision.released_content,
            "stopped_reason": reason,
            "output_decision": decision.as_dict(),
        }
