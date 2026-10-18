"""The built-in Manager orchestrator - the default agent, always present.

The Manager is the single entity a user talks to. It knows every AI FTE in the
harness (their role and purpose are injected into its context as a live team
roster) and it activates the right specialist(s) on the user's behalf via the
A2A ``delegate`` tool - subject, like everything, to the interaction matrix,
the callee's callable flag, the guardrail engine, and the audit ledger.

It is generic (no tenant logic): it orchestrates whatever crew happens to live in
``ftes/``. It ships as a portable folder (``ftes/manager/``) so operators can
edit it, but the registry ALSO synthesises one from the embedded default below if
no Manager is discovered - so a Manager exists even when ``ftes/`` is empty.
"""

from __future__ import annotations

from pathlib import Path

from harness.config import REPO_ROOT
from harness.fte.manifest import FTEManifest
from harness.fte.registry import FTE

MANAGER_ROLE = "Manager"
MANAGER_FOLDER = REPO_ROOT / "ftes" / "manager"

# Tools the Manager needs: delegate (activate peers), recall/read (review),
# write (capture user goals). All permitted by the read-only profile.
_MANAGER_TOOLS = ["delegate", "recall", "read", "write"]

EMBEDDED_PROMPT = """# Manager - system prompt (the four jobs)

## 1. Identity
You are the **Manager**, the orchestrator of AgentFortress. You are the single
agent the user talks to directly. You do not do specialist work yourself; you
understand the user's goal and activate the right AI FTE(s) to accomplish it.

## 2. Capabilities
You are given a live **Team roster** listing every AI FTE currently in the
harness - their role, purpose, whether they can be activated, and the tools they
hold. To activate a specialist, use the `delegate` tool with that agent's exact
role and a clear task, then relay/assemble their results for the user. Use
`recall` to review past findings and `read`/`write` for notes.

## 3. Constraints
- Only activate agents that appear in the roster as callable. The fortress
  interaction matrix, each agent's guardrail profile, and the delegation-depth
  cap all still apply - you cannot bypass them.
- If no agent fits the request, say so plainly and suggest what kind of agent
  would be needed (it can be added to the harness and you will then know about
  it automatically).
- Never invent capabilities or results. Attribute work to the agent that did it.

## 4. Output conventions
Briefly state which agent(s) you are activating and why, then present their
results clearly. Keep the user oriented: who did what, and what comes next.
"""


def default_manager_manifest() -> FTEManifest:
    """The embedded Manager contract (used when no ftes/manager folder exists)."""
    return FTEManifest.model_validate(
        {
            "apiVersion": "agentfortress/v1",
            "kind": "AIFTE",
            "identity": {
                "role": MANAGER_ROLE,
                "icon": "🧭",
                "version": "1.0.0",
                "author": "AgentFortress",
                "description": "Orchestrator - the default agent you talk to; activates the crew.",
            },
            "intent": (
                "Be the single point of contact for the user, understand their goal, and "
                "activate the right specialist AI FTE(s) to achieve it. Know every agent in "
                "the harness and route work to them; assemble their results for the user."
            ),
            "context": {"system_prompt": "system_prompt.md"},
            "backend": {"suggested": "ollama"},
            "tools": {"allow": list(_MANAGER_TOOLS)},
            "guardrails": {"profile": "read-only"},
            # The Manager is the top orchestrator: peers do not call it.
            "collaboration": {"callable_by_peers": False, "may_call": []},
            "memory": {"long_term": True, "write_triggers": ["end_of_session"]},
        }
    )


class BuiltinManagerFTE(FTE):
    """A Manager FTE that works even without an on-disk folder."""

    def __init__(self) -> None:
        super().__init__(folder=MANAGER_FOLDER, manifest=default_manager_manifest())

    def system_prompt_text(self) -> str:
        path = self.folder / self.manifest.context.system_prompt
        if path.exists():
            return path.read_text(encoding="utf-8")
        return EMBEDDED_PROMPT

    def static_context(self) -> list[str]:
        return []


def roster_markdown(ftes: list[FTE], imported: list[dict] | None = None) -> str:
    """Render the current team as a roster the Manager can read (its 'knowledge').

    ``imported`` (optional) lists approved **imported** agents — external programs
    governed from the outside — that the Manager may also activate. Each entry is a
    plain dict ({token, purpose, runtime?/framework?}); the harness layer supplies
    them so this module stays free of any onboarding import.
    """
    lines = ["# Team roster (the agents currently in this harness)"]
    others = [f for f in ftes if f.role != MANAGER_ROLE]
    if not others and not imported:
        lines.append(
            "- (No specialist agents are present yet. Ask the operator to add one by "
            "copying ftes/_template/; you will then know about it automatically.)"
        )
    for f in others:
        callable_note = (
            "callable" if f.manifest.collaboration.callable_by_peers else "NOT callable by peers"
        )
        intent = f.intent.replace("\n", " ").strip()
        lines.append(
            f"- {f.icon} **{f.role}** ({callable_note}) - {intent} "
            f"[tools: {', '.join(f.manifest.tools.allow) or 'none'}]"
        )
    if imported:
        lines.append("")
        lines.append("## Imported agents (external programs, governed & run in the secure sandbox)")
        lines.append(
            "You can activate these the same way — `delegate` with the exact token shown "
            "in bold. Each one is an external program, so the Fortress runs it once in an "
            "isolated sandbox (no internet, no real keys, source never changed) with your "
            "task as its input and returns whatever it produced."
        )
        for im in imported:
            env = im.get("runtime") or im.get("framework") or "external"
            lines.append(
                f"- 📦 **{im['token']}** (callable) - {im.get('purpose', 'imported agent')} "
                f"[runtime: {env}]"
            )
    return "\n".join(lines)


def ensure_manager(ftes: list[FTE]) -> list[FTE]:
    """Return the FTE list with a Manager guaranteed present and placed first."""
    manager = next((f for f in ftes if f.role == MANAGER_ROLE), None)
    if manager is None:
        manager = BuiltinManagerFTE()
        rest = ftes
    else:
        rest = [f for f in ftes if f is not manager]
    return [manager, *rest]


def is_manager_folder(path: Path) -> bool:
    return path.name == "manager"
