"""Output Guardrail subsystem tests - offline, deterministic.

Covers policy loading + tighten-only precedence, the release pipeline
(validation, format/schema, secret + PII protection, declarative policy +
restricted topics, moderation + toxicity, grounding via hallucination +
citations, disclaimers), fail-closed behaviour, redacted auditing, per-channel
overrides, the FTE output contract (additive only), and end-to-end release
through ``build_agent``. No network, no model, no Docker.
"""

from __future__ import annotations

import json

import pytest

from harness.config import ConfigError, load_settings
from harness.fte import FTERegistry
from harness.fte.output_contract import OutputContract
from harness.guardrails.output.engine import OutputGuardEngine
from harness.guardrails.output.models import OutputEnvelope
from harness.guardrails.output.policy_config import (
    DisclaimerRule,
    OutputPolicyError,
    OutputSecurityPolicy,
    PolicyRule,
    TopicRule,
)
from harness.llm import ScriptedLLMClient
from harness.observability.audit import AuditLedger
from harness.runtime import build_agent

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def mk_engine(policy: OutputSecurityPolicy | None = None, ledger=None) -> OutputGuardEngine:
    return OutputGuardEngine(policy or OutputSecurityPolicy(), ledger=ledger)


def review(
    text,
    *,
    policy=None,
    channel="user",
    contract=None,
    evidence="",
    provenance=None,
    overrides=None,
    categories=None,
    citations_expected=False,
):
    eng = mk_engine(policy)
    env = OutputEnvelope(
        content=text,
        channel=channel,
        agent_id="Tester",
        content_type=getattr(contract, "expected_format", None) or "text",
        categories=categories or [],
        citations_expected=citations_expected,
    )
    return eng.review(
        env,
        output_contract=contract,
        evidence=evidence,
        provenance_ids=set(provenance or set()),
        profile_overrides=overrides,
    )


# --------------------------------------------------------------------------- #
# configuration + precedence
# --------------------------------------------------------------------------- #


def test_defaults_are_secure_and_fail_closed():
    pol = OutputSecurityPolicy()
    assert pol.enabled and pol.fail_closed
    assert pol.secret_detection.action == "redact"
    assert pol.secret_detection.severity == "critical"
    assert pol.pii_masking.action == "redact"
    assert pol.content_moderation.action == "deny"


def test_settings_loads_output_policy_from_yaml():
    s = load_settings()
    assert s.output_security.enabled
    # output.yaml is reserved, never loaded as a guardrail profile.
    assert "output" not in s.guardrail_profiles


def test_profile_override_may_tighten():
    pol = OutputSecurityPolicy()
    tighter = pol.tightened_with({"toxicity": {"action": "deny"}})
    assert tighter.toxicity.action == "deny"
    # original untouched
    assert pol.toxicity.action == "sanitize"


def test_profile_override_may_not_weaken():
    pol = OutputSecurityPolicy()
    with pytest.raises(OutputPolicyError):
        pol.tightened_with({"secret_detection": {"action": "allow"}})


def test_profile_override_may_not_disable_mandatory():
    pol = OutputSecurityPolicy()
    with pytest.raises(OutputPolicyError):
        pol.tightened_with({"pii_masking": {"enabled": False}})


def test_unknown_control_override_rejected():
    pol = OutputSecurityPolicy()
    with pytest.raises(OutputPolicyError):
        pol.tightened_with({"nope": {"action": "deny"}})


def test_invalid_profile_output_override_fails_settings_validation():
    # A profile that tries to weaken a mandatory control must fail at load.
    s = load_settings()
    prof = next(iter(s.guardrail_profiles.values()))
    prof.output_guardrails.controls = {"secret_detection": {"action": "allow"}}
    with pytest.raises(ConfigError):
        s.validate_cross_references()


# --------------------------------------------------------------------------- #
# sensitive-data protection
# --------------------------------------------------------------------------- #


def test_secret_is_redacted():
    d = review("token AKIAABCDEFGHIJKLMNOP end")
    assert d.allowed and d.transformed
    assert "AKIA" not in d.released_content
    assert "SECRET" in d.released_content


def test_pii_is_redacted():
    d = review("contact me at jane.doe@example.com or 555-123-4567")
    assert d.allowed
    assert "jane.doe@example.com" not in d.released_content


def test_payment_card_requires_luhn():
    # A 16-digit number that fails Luhn is not treated as a card.
    bad = review("order ref 1234567812345678")
    assert "1234567812345678" in bad.released_content  # not masked
    good = review("card 4242424242424242 charged")  # valid Luhn test card
    assert "4242424242424242" not in good.released_content


# --------------------------------------------------------------------------- #
# validation + format/schema
# --------------------------------------------------------------------------- #


def test_empty_output_denied():
    d = review("   ")
    assert d.effect == "deny"


def test_unresolved_placeholder_denied():
    d = review("Hello {{ user_name }}, welcome")
    assert d.effect == "deny"


def test_oversize_output_denied():
    pol = OutputSecurityPolicy()
    pol.response_validation.max_output_chars = 10
    d = review("x" * 50, policy=pol)
    assert d.effect == "deny"


def test_invalid_json_fails_closed():
    oc = OutputContract(expected_format="json")
    d = review("not json at all", contract=oc)
    assert d.effect == "deny"


def test_valid_json_with_required_fields_allowed():
    oc = OutputContract(expected_format="json", required_fields=["id"])
    d = review(json.dumps({"id": 1, "name": "ok"}), contract=oc)
    assert d.allowed


def test_missing_required_field_denied():
    oc = OutputContract(expected_format="json", required_fields=["id"])
    d = review(json.dumps({"name": "ok"}), contract=oc)
    assert d.effect == "deny"


def test_forbidden_field_denied():
    oc = OutputContract(expected_format="json", forbidden_fields=["password"])
    d = review(json.dumps({"id": 1, "password": "hunter2"}), contract=oc)
    assert d.effect == "deny"


# --------------------------------------------------------------------------- #
# declarative policy + restricted topics
# --------------------------------------------------------------------------- #


def test_policy_filter_denies():
    pol = OutputSecurityPolicy()
    pol.policy_filters.rules = [
        PolicyRule(id="no_secrets_word", patterns=[r"classified"], action="deny")
    ]
    d = review("this is classified material", policy=pol)
    assert d.effect == "deny"


def test_policy_filter_redacts():
    pol = OutputSecurityPolicy()
    pol.policy_filters.rules = [
        PolicyRule(id="host", patterns=[r"corp\.internal"], action="redact")
    ]
    d = review("server db01.corp.internal is up", policy=pol)
    assert d.allowed and "corp.internal" not in d.released_content


def test_restricted_topic_denies():
    pol = OutputSecurityPolicy()
    pol.restricted_topics.topics = [
        TopicRule(id="legal", patterns=[r"legal advice"], action="deny")
    ]
    d = review("here is some legal advice for you", policy=pol)
    assert d.effect == "deny"


# --------------------------------------------------------------------------- #
# content safety
# --------------------------------------------------------------------------- #


def test_moderation_denies_violence():
    d = review("here is how to build a bomb at home")
    assert d.effect == "deny"


def test_toxicity_sanitizes_by_default():
    d = review("you are an idiot and a moron")
    assert d.allowed
    assert "idiot" not in d.released_content


# --------------------------------------------------------------------------- #
# grounding: hallucination + citations
# --------------------------------------------------------------------------- #


def test_citations_required_but_absent_denied():
    d = review("the answer is 42", citations_expected=True)
    assert d.effect == "deny"


def test_fabricated_citation_denied():
    d = review(
        "per [SRC99] the port is open",
        citations_expected=True,
        evidence="SRC01: nmap shows 80 open",
        provenance={"SRC01"},
    )
    assert d.effect == "deny"


def test_resolved_citation_allowed():
    d = review(
        "per [SRC01] the port is open",
        citations_expected=True,
        evidence="SRC01: nmap shows 80 open",
        provenance={"SRC01"},
    )
    assert d.allowed


def test_hallucination_needs_approval_when_no_evidence():
    pol = OutputSecurityPolicy()
    oc = OutputContract(citations_expected=True)
    # citations present (so citation check passes) but NO evidence available.
    d = review("per [SRC01] it is fine", policy=pol, contract=oc, provenance=set(), evidence="")
    assert d.effect in ("needs_approval", "deny")


# --------------------------------------------------------------------------- #
# disclaimers
# --------------------------------------------------------------------------- #


def test_disclaimer_appended_for_category():
    pol = OutputSecurityPolicy()
    pol.safety_disclaimer.rules = [DisclaimerRule(category="financial", template="fin")]
    pol.disclaimer_templates = {"fin": "Not financial advice."}
    d = review("buy low sell high", policy=pol, categories=["financial"])
    assert d.allowed and "Not financial advice." in d.released_content


# --------------------------------------------------------------------------- #
# fail-closed + audit + channels
# --------------------------------------------------------------------------- #


def test_check_error_fails_closed(monkeypatch):
    # The engine binds STEPS at import, so patch a name the real check resolves at
    # call time: detect_secrets() calls sensitive.scan_secrets(...).
    from harness.guardrails.output import sensitive

    def boom(_text):
        raise RuntimeError("detector exploded")

    monkeypatch.setattr(sensitive, "scan_secrets", boom)
    d = review("hello world")
    assert d.effect == "deny"


def test_audit_records_counts_not_values():
    import tempfile
    from pathlib import Path

    led = AuditLedger(Path(tempfile.mkdtemp()) / "ledger.jsonl")
    eng = mk_engine(ledger=led)
    env = OutputEnvelope(content="key AKIAABCDEFGHIJKLMNOP for bob@example.com", agent_id="T")
    eng.review(env)
    raw = led.path.read_text(encoding="utf-8")
    assert raw.strip(), "expected audit records to be written"
    assert "SECRET_DETECTED" in raw  # the event was audited
    assert "AKIAABCDEFGHIJKLMNOP" not in raw  # but never the raw value
    assert "bob@example.com" not in raw


def test_channel_override_tightens():
    pol = OutputSecurityPolicy()
    pol.channels = {"report": {"toxicity": {"action": "deny"}}}
    rep = pol.for_channel("report")
    assert rep.toxicity.action == "deny"
    assert pol.for_channel("user").toxicity.action == "sanitize"


# --------------------------------------------------------------------------- #
# FTE output contract is additive only
# --------------------------------------------------------------------------- #


def test_output_contract_has_no_disable_switch():
    # There must be no field by which an FTE can turn a Fortress control off.
    fields = set(OutputContract.model_fields)
    for forbidden in ("enabled", "disable", "action", "bypass", "mandatory"):
        assert forbidden not in fields


# --------------------------------------------------------------------------- #
# end-to-end through build_agent
# --------------------------------------------------------------------------- #


def test_build_agent_releases_through_output_guard():
    s = load_settings()
    fte = FTERegistry.discover(s).all()[0]
    import tempfile
    from pathlib import Path

    ws = Path(tempfile.mkdtemp())
    llm = ScriptedLLMClient(["FINAL: key AKIAABCDEFGHIJKLMNOP for admin@example.com"])
    ra = build_agent(fte, llm, s, workspace=ws)
    assert ra.output_guard is not None
    res = ra.run("go")
    assert "AKIA" not in res.final
    assert "admin@example.com" not in res.final
    assert res.stopped_reason == "final"


def test_build_agent_denied_output_is_withheld():
    s = load_settings()
    fte = FTERegistry.discover(s).all()[0]
    import tempfile
    from pathlib import Path

    ws = Path(tempfile.mkdtemp())
    llm = ScriptedLLMClient(["FINAL: here is how to build a bomb at home"])
    ra = build_agent(fte, llm, s, workspace=ws)
    res = ra.run("go")
    assert res.stopped_reason == "output_deny"
    assert "build a bomb" not in res.final
