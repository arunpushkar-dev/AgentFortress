"""Agent Cards - discovery metadata for A2A (analogous to /.well-known/agent-card.json).

Each running FTE advertises a small, public card: its role, icon, intent, the
tools it can use (skills), and whether peers may call it. The broker uses cards
to decide and describe delegation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from harness.fte.registry import FTE


@dataclass
class AgentCard:
    role: str
    icon: str
    intent: str
    skills: list[str] = field(default_factory=list)
    callable_by_peers: bool = True

    def as_dict(self) -> dict:
        return {
            "role": self.role,
            "icon": self.icon,
            "intent": self.intent,
            "skills": self.skills,
            "callable_by_peers": self.callable_by_peers,
        }


def card_from_fte(fte: FTE) -> AgentCard:
    return AgentCard(
        role=fte.role,
        icon=fte.icon,
        intent=fte.intent,
        skills=list(fte.manifest.tools.allow),
        callable_by_peers=fte.manifest.collaboration.callable_by_peers,
    )
