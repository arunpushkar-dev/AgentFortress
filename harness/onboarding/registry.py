"""Agent Registry — persist import transactions, tenant-isolated and integrity-aware.

Records live at ``<imports_root>/<tenant>/<agent>/import.json`` next to the sealed
``original/``. Persistence is dict-based (the transaction is serialized via
``to_dict``); read endpoints return the dict directly. Tenant/agent ids are
validated (``paths.validate_id``) so a crafted id cannot address another tenant's
subtree, and listing/get are always scoped by ``tenant_id``.
"""

from __future__ import annotations

import json
from typing import Any

from harness.onboarding import paths
from harness.onboarding.integrity import Integrity, verify
from harness.onboarding.models import ImportStatus, ImportTransaction


class AgentRegistry:
    def save(self, txn: ImportTransaction) -> None:
        rec_path = paths.record_path(txn.tenant_id, txn.agent_id)
        rec_path.parent.mkdir(parents=True, exist_ok=True)
        rec_path.write_text(json.dumps(txn.to_dict(), indent=2, default=str), encoding="utf-8")

    def load(self, tenant_id: str, agent_id: str) -> dict[str, Any] | None:
        paths.validate_id(tenant_id, kind="tenant_id")
        paths.validate_id(agent_id, kind="agent_id")
        rec_path = paths.record_path(tenant_id, agent_id)
        if not rec_path.exists():
            return None
        return json.loads(rec_path.read_text(encoding="utf-8"))

    def list_for_tenant(self, tenant_id: str) -> list[dict[str, Any]]:
        paths.validate_id(tenant_id, kind="tenant_id")
        base = paths.imports_root() / tenant_id
        if not base.exists():
            return []
        out = []
        for agent_dir in sorted(base.iterdir()):
            rec = agent_dir / "import.json"
            if rec.is_file():
                try:
                    out.append(json.loads(rec.read_text(encoding="utf-8")))
                except json.JSONDecodeError:
                    continue
        return out

    def update_status(
        self, tenant_id: str, agent_id: str, status: ImportStatus, *, error: str = ""
    ) -> dict[str, Any] | None:
        rec = self.load(tenant_id, agent_id)
        if rec is None:
            return None
        rec["status"] = str(status)
        if error:
            rec["error_message"] = error
        rec.setdefault("status_history", []).append({"status": str(status)})
        paths.record_path(tenant_id, agent_id).write_text(
            json.dumps(rec, indent=2, default=str), encoding="utf-8"
        )
        return rec

    def save_dict(self, rec: dict[str, Any]) -> None:
        """Persist an already-serialized record (used by mutation endpoints)."""
        tenant_id = paths.validate_id(rec["tenant_id"], kind="tenant_id")
        agent_id = paths.validate_id(rec["agent_id"], kind="agent_id")
        paths.record_path(tenant_id, agent_id).write_text(
            json.dumps(rec, indent=2, default=str), encoding="utf-8"
        )

    def verify_integrity(self, tenant_id: str, agent_id: str) -> tuple[bool, list[str]]:
        """Recompute the sealed tree's hash and compare to the stored integrity."""
        rec = self.load(tenant_id, agent_id)
        if rec is None:
            return False, ["no such agent"]
        integ = rec.get("integrity") or {}
        expected = Integrity(
            agent_package_hash=integ.get("agent_package_hash", ""),
            file_hashes=integ.get("file_hashes", {}),
        )
        return verify(paths.original_dir(tenant_id, agent_id), expected)
