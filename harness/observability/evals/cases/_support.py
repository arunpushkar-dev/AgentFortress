"""Shared, offline helpers for eval cases.

Kept tiny and import-light. Nothing here performs network I/O, starts a model
backend, or executes imported agent code.
"""

from __future__ import annotations

from pathlib import Path


def repo_root() -> Path | None:
    """Return the repository checkout root, or ``None`` if running from an
    installed package outside a checkout.

    Located structurally from this file (``harness/observability/evals/cases``),
    confirmed by the presence of ``pyproject.toml``. Repo-artifact evals use this
    to skip gracefully when AgentFortress is installed as a library rather than a
    working tree.
    """
    root = Path(__file__).resolve().parents[4]
    return root if (root / "pyproject.toml").is_file() else None
