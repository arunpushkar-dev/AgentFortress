"""Audit Service for onboarding — maps lifecycle events onto the AuditLedger.

Reuses the fortress's append-only ledger (``harness.observability.audit``). Every
event carries the spec's required fields (event_id, tenant/agent/version, optional
skill, policy_version, actor, action, outcome, correlation_id). Sensitive payloads
are never written — only identifiers, counts and outcomes.
"""

from __future__ import annotations

import uuid

from harness.observability.audit import AuditLedger

# The canonical onboarding event names (spec "AUDIT REQUIREMENTS").
EVENTS = {
    "agent_uploaded",
    "analysis_started",
    "analysis_completed",
    "capability_detected",
    "skill_detected",
    "skill_enabled",
    "skill_disabled",
    "skill_permission_changed",
    "subagent_detected",
    "risk_classification_generated",
    "admin_reviewed",
    "capability_approved",
    "capability_denied",
    "validation_started",
    "validation_completed",
    "agent_approved",
    "agent_rejected",
    "agent_started",
    "agent_stopped",
    "policy_changed",
    "integrity_verified",
    "integrity_failed",
    "skill_integrity_changed",
    "skill_invoked",
    "runtime_action_allowed",
    "runtime_action_denied",
    "approval_requested",
    "update_drift_detected",
    "update_no_drift",
    "update_staged",
    "update_applied",
    "update_apply_refused",
    "update_rolled_back",
    "agent_deleted",
    "manifest_generation_failed",
}


class OnboardingAudit:
    def __init__(self, ledger: AuditLedger | None = None, *, correlation_id: str = "") -> None:
        self.ledger = ledger or AuditLedger()
        self.correlation_id = correlation_id or uuid.uuid4().hex

    def emit(
        self,
        action: str,
        *,
        tenant_id: str,
        agent_id: str,
        agent_version: str = "",
        outcome: str = "ok",
        actor: str = "system",
        skill_id: str = "",
        skill_version: str = "",
        policy_version: str = "",
        **extra,
    ) -> dict:
        rec = {
            "type": "agent_onboarding",
            "event_id": uuid.uuid4().hex,
            "event": action,
            "action": action,
            "tenant_id": tenant_id,
            "agent_id": agent_id,
            "agent_version": agent_version,
            "actor": actor,
            "outcome": outcome,
            "correlation_id": self.correlation_id,
        }
        if skill_id:
            rec["skill_id"] = skill_id
        if skill_version:
            rec["skill_version"] = skill_version
        if policy_version:
            rec["policy_version"] = policy_version
        # extra carries only safe metadata (counts, ids, levels) — never payloads/secrets
        rec.update({k: v for k, v in extra.items() if v is not None})
        return self.ledger.append(rec)
