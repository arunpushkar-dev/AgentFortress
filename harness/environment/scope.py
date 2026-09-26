"""Scope Authorization Gate - the human-approval boundary for active operations.

Nothing active (scanning, probing) may run against a target until a human has
authorized that target's scope. Authorizations are recorded (who, when, what)
and persisted, and feed the autonomy guardrail (ASI09: human-agent trust). This
is the fortress's rules-of-engagement enforcement.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

_DEFAULT_STORE = Path(__file__).resolve().parents[2] / ".harness" / "scopes.json"


def store_path(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    override = os.environ.get("AGENTFORTRESS_SCOPES")
    return Path(override) if override else _DEFAULT_STORE


@dataclass
class ScopeAuthorization:
    target: str
    scopes: list[str]
    approved_by: str
    note: str = ""
    ts: str = ""


class ScopeStore:
    """Persisted set of human-approved target scopes."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = store_path(path)

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, data: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def authorize(
        self, target: str, scopes: list[str], approved_by: str, note: str = ""
    ) -> ScopeAuthorization:
        """Record a human approval for a target scope (the gate's 'yes')."""
        auth = ScopeAuthorization(
            target=target,
            scopes=list(scopes),
            approved_by=approved_by,
            note=note,
            ts=datetime.now(UTC).isoformat(),
        )
        data = self._load()
        data[target] = asdict(auth)
        self._save(data)
        return auth

    def is_authorized(self, target: str, scope: str | None = None) -> bool:
        data = self._load()
        if target not in data:
            return False
        if scope is None:
            return True
        return scope in data[target].get("scopes", [])

    def revoke(self, target: str) -> bool:
        data = self._load()
        if target in data:
            del data[target]
            self._save(data)
            return True
        return False

    def list(self) -> list[ScopeAuthorization]:
        return [ScopeAuthorization(**v) for v in self._load().values()]
