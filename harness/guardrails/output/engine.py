"""The Output Guard engine - the release pipeline.

Agent creates content; the Fortress governs release. Every externally-visible
output passes through this ordered pipeline (section 19) before it reaches a
consumer. Transformations (sanitize/mask/redact/disclaimer) are applied in order
on a shared context so each check is computed once; after any transformation a
final validation pass runs. Security-critical failures fail closed. Every decision
is audited (redacted). Reuses the engine's Effect + the append-only AuditLedger.
"""

from __future__ import annotations

from harness.guardrails.output import (
    content,
    disclaimers,
    evidence,
    sensitive,
    validation,
)
from harness.guardrails.output import (
    policy as policy_checks,
)
from harness.guardrails.output.models import (
    OUTPUT_ALLOWED,
    OUTPUT_DENIED,
    OUTPUT_GUARDRAILS_EVALUATED,
    OUTPUT_REDACTED,
    OUTPUT_SANITIZED,
    OutputDecision,
    OutputEnvelope,
    PipelineContext,
)
from harness.guardrails.output.policy_config import OutputSecurityPolicy
from harness.observability.audit import AuditLedger

# The deterministic pipeline order (section 19).
STEPS: list = [
    ("response_validation", validation.validate_response),
    ("format_enforcement", validation.enforce_format),
    ("secret_detection", sensitive.detect_secrets),
    ("pii_masking", sensitive.detect_pii),
    ("policy_filters", policy_checks.policy_filters),
    ("restricted_topics", policy_checks.restricted_topics),
    ("content_moderation", content.moderation),
    ("toxicity", content.toxicity),
    ("hallucination", evidence.hallucination),
    ("citations", evidence.citations),
    ("safety_disclaimer", disclaimers.apply),
]
# Security-critical controls: an unexpected error here fails closed regardless.
CRITICAL = {
    "response_validation",
    "format_enforcement",
    "secret_detection",
    "pii_masking",
    "policy_filters",
    "restricted_topics",
}


class OutputGuardEngine:
    """Evaluates an OutputEnvelope against the (effective) output policy."""

    def __init__(
        self, base_policy: OutputSecurityPolicy, ledger: AuditLedger | None = None
    ) -> None:
        self.base_policy = base_policy
        self.ledger = ledger

    def effective_policy(
        self, channel: str, profile_overrides: dict | None
    ) -> OutputSecurityPolicy:
        # Profile may only tighten; operator per-channel overrides then apply.
        return self.base_policy.tightened_with(profile_overrides).for_channel(channel)

    def review(
        self,
        envelope: OutputEnvelope,
        *,
        output_contract=None,
        evidence: str = "",
        provenance_ids: set[str] | None = None,
        profile_overrides: dict | None = None,
    ) -> OutputDecision:
        pol = self.effective_policy(envelope.channel, profile_overrides)
        if not pol.enabled:
            return OutputDecision(
                effect="allow", released_content=envelope.content, reason="output security disabled"
            )

        ctx = PipelineContext(
            envelope=envelope,
            policy=pol,
            text=str(envelope.content),
            evidence=evidence or "",
            provenance_ids=set(provenance_ids or set()),
            output_contract=output_contract,
        )
        checks, violations, denied = [], [], None

        for name, fn in STEPS:
            try:
                res = fn(ctx)
            except Exception as exc:  # noqa: BLE001
                if name in CRITICAL or pol.fail_closed:
                    self._audit(
                        envelope, OUTPUT_DENIED, reason=f"{name} errored: {exc}", check=name
                    )
                    return self._deny(envelope, f"output guardrail '{name}' errored (fail-closed)")
                continue  # advisory control error -> skip
            if res is None:
                continue
            checks.append(res)
            if not res.fired:
                continue
            self._audit(
                envelope,
                res.event or OUTPUT_GUARDRAILS_EVALUATED,
                reason=res.reason,
                check=res.name,
                severity=res.severity,
                details=res.details,
            )
            if res.effect == "deny":
                violations.append(res)
                denied = res
                break
            if res.transform is not None:
                ctx.text = res.transform
                ctx.dirty = True
                ctx.transformations.append(res.name)
                act = res.details.get("action", "sanitize")
                self._audit(
                    envelope,
                    OUTPUT_REDACTED if act in ("redact", "mask") else OUTPUT_SANITIZED,
                    reason=res.reason,
                    check=res.name,
                )
            if res.violation:
                violations.append(res)

        if denied is not None:
            return self._deny(envelope, denied.reason, checks, violations, ctx.transformations)

        # Re-validate after transformations (must not have reintroduced content).
        if ctx.dirty:
            try:
                fres = validation.final_validate(ctx)
            except Exception as exc:  # noqa: BLE001 - fail closed
                return self._deny(envelope, f"final validation errored: {exc}")
            if fres is not None and fres.violation:
                self._audit(envelope, fres.event, reason=fres.reason, check="final_validation")
                return self._deny(
                    envelope, fres.reason, checks, [*violations, fres], ctx.transformations
                )

        needs = any(v.effect == "needs_approval" for v in violations)
        if needs:
            reason = next(v.reason for v in violations if v.effect == "needs_approval")
            self._audit(envelope, OUTPUT_DENIED, reason=f"needs approval: {reason}")
            return OutputDecision(
                effect="needs_approval",
                released_content=f"[output held for human approval by AgentFortress: {reason}]",
                reason=reason,
                checks=checks,
                violations=violations,
                transformations=ctx.transformations,
            )

        self._audit(
            envelope,
            OUTPUT_ALLOWED,
            reason="released",
            details={"transformations": ctx.transformations},
        )
        return OutputDecision(
            effect="allow",
            released_content=ctx.text,
            reason="released",
            checks=checks,
            violations=violations,
            transformations=ctx.transformations,
        )

    # --- helpers ------------------------------------------------------------- #

    def _deny(
        self, envelope, reason, checks=None, violations=None, transformations=None
    ) -> OutputDecision:
        self._audit(envelope, OUTPUT_DENIED, reason=reason)
        return OutputDecision(
            effect="deny",
            released_content=f"[output withheld by AgentFortress output policy: {reason}]",
            reason=reason,
            checks=checks or [],
            violations=violations or [],
            transformations=transformations or [],
        )

    def _audit(
        self,
        envelope: OutputEnvelope,
        event: str,
        *,
        reason: str = "",
        check: str = "",
        severity: str = "",
        details: dict | None = None,
    ) -> None:
        if self.ledger is None:
            return
        rec = {
            "type": "output_guardrail",
            "event": event,
            "actor": envelope.agent_id,
            "output_id": envelope.output_id,
            "trace_id": envelope.trace_id,
            "session_id": envelope.session_id,
            "channel": envelope.channel,
            "policy_version": self.base_policy.version,
        }
        if check:
            rec["check"] = check
        if severity:
            rec["severity"] = severity
        if reason:
            rec["reason"] = reason
        # Redact: only safe metadata (counts/labels), never raw detected values.
        if details and not self.base_policy.redact_values_in_audit:
            rec["details"] = details
        elif details:
            safe = {
                k: v
                for k, v in details.items()
                if k
                in (
                    "action",
                    "counts",
                    "rules",
                    "topics",
                    "categories",
                    "fabricated",
                    "mode",
                    "transformations",
                    "score",
                )
            }
            if "counts" in safe and isinstance(safe["counts"], dict):
                safe["counts"] = {
                    k: int(v) for k, v in safe["counts"].items()
                }  # counts, not values
            rec["details"] = safe
        self.ledger.append(rec)


class OutputGuard:
    """Per-session wrapper bound to one agent/channel; the loop calls review()."""

    def __init__(
        self,
        engine: OutputGuardEngine,
        *,
        channel: str,
        agent_id: str,
        output_contract=None,
        profile_overrides: dict | None = None,
        trace_id: str = "",
        session_id: str = "",
    ) -> None:
        self.engine = engine
        self.channel = channel
        self.agent_id = agent_id
        self.output_contract = output_contract
        self.profile_overrides = profile_overrides
        self.trace_id = trace_id
        self.session_id = session_id
        self._n = 0

    def review(
        self, content, *, evidence: str = "", provenance_ids: set[str] | None = None
    ) -> OutputDecision:
        self._n += 1
        oc = self.output_contract
        fmt = getattr(oc, "expected_format", None) if oc else None
        env = OutputEnvelope(
            content=content,
            channel=self.channel,
            content_type=fmt or "text",
            agent_id=self.agent_id,
            trace_id=self.trace_id,
            session_id=self.session_id,
            output_id=f"{self.session_id or 'sess'}-{self._n}",
            citations_expected=bool(getattr(oc, "citations_expected", False)) if oc else False,
            expected_schema=getattr(oc, "expected_schema", None) if oc else None,
            categories=list(getattr(oc, "categories", []) or []) if oc else [],
            data_classification=getattr(oc, "data_classification", None) if oc else None,
        )
        return self.engine.review(
            env,
            output_contract=oc,
            evidence=evidence,
            provenance_ids=provenance_ids,
            profile_overrides=self.profile_overrides,
        )
