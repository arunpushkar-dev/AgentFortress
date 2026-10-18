"""Agent Auto-Onboarding Engine — import any agent, govern it from the outside.

Bring an agent exactly as built (folder / zip / local path). The Fortress seals an
immutable copy, statically analyzes its runtime, frameworks, models, tools, skills,
sub-agents, data, network and secrets, builds a capability graph, scores risk
deterministically, and generates governance config **outside** the source. The
imported agent is never modified.

Entry point: :class:`harness.onboarding.controller.ImportController`.
The package ``__init__`` stays light (no heavy imports) so API modules can import
submodules directly without pulling the whole analyzer set at import time.
"""

from __future__ import annotations

from harness.onboarding.models import (
    ImportStatus,
    ImportTransaction,
    SourceType,
)

__all__ = ["ImportStatus", "ImportTransaction", "SourceType", "get_controller"]


def get_controller(*args, **kwargs):
    """Lazy accessor for the ImportController (avoids importing analyzers eagerly)."""
    from harness.onboarding.controller import ImportController

    return ImportController(*args, **kwargs)
