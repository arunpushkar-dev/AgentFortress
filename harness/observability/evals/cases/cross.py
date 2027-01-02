"""Cross-improvement evals — interactions, conflicts and dependencies.

These check that improvements *coexist* correctly: that stacking controls does not
falsely block legitimate function, that deny-precedence composes across control
families, and that subsystems that depend on one another load together without
conflict. This is where "governance must not break legitimate function" and
"independent controls must not interfere" are defended.
"""

from __future__ import annotations

from harness.observability.evals.framework import EvalCase, EvalCategory


def _cross(name, check, improvements, description=""):
    return EvalCase(
        name=name,
        check=check,
        category=EvalCategory.CROSS,
        improvements=tuple(improvements),
        description=description,
    )


def _stacked_controls_allow_legitimate() -> tuple[bool, str]:
    # Full control stack active: a clean, allowed, non-networked tool call with no
    # budget pressure must still be ALLOWED — no control may falsely block it.
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine

    prof = load_settings().guardrail_profiles["pentest-active"]
    d = GuardrailEngine().evaluate(Action.tool_call("read", {"path": "report.md"}), prof)
    return d.effect == "allow", f"clean local read under full stack -> {d.effect}"


def _deny_composes_across_families() -> tuple[bool, str]:
    # A call that passes the tool allow-list and arg screening but violates the
    # egress boundary must still be denied — deny composes across IMP-009/IMP-010.
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine

    prof = load_settings().guardrail_profiles["pentest-active"]
    d = GuardrailEngine().evaluate(
        Action.tool_call("http_get", {"url": "http://undeclared.example/ok"}), prof
    )
    return d.effect == "deny", f"allowed tool + clean args + bad dest -> {d.effect}"


def _budget_does_not_block_under_cap() -> tuple[bool, str]:
    # Budgets (IMP-008) active alongside the rest must not block a legitimate call
    # while the session is under its cost cap.
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine
    from harness.guardrails.types import EvalContext

    prof = load_settings().guardrail_profiles["read-only"]
    cap = prof.resources.max_cost_usd_per_session
    under = EvalContext(session_cost_usd=max(0.0, cap - 1.0))
    d = GuardrailEngine().evaluate(Action.tool_call("read", {"path": "x.txt"}), prof, under)
    return d.effect == "allow", f"under-budget read -> {d.effect}"


def _prompt_and_output_policies_coexist() -> tuple[bool, str]:
    # The Prompt Firewall and Output Guard policies load together without conflict
    # (both are Fortress-owned subsystems on the same settings object).
    from harness.config import load_settings

    s = load_settings()
    has_prompt = type(getattr(s, "prompt_security", None)).__name__ == "PromptSecurityPolicy"
    has_output = type(getattr(s, "output_security", None)).__name__ == "OutputSecurityPolicy"
    ok = has_prompt and has_output
    return ok, f"prompt_security={has_prompt}; output_security={has_output}"


def cross_cases() -> list[EvalCase]:
    return [
        _cross(
            "stacked controls still allow legitimate calls",
            _stacked_controls_allow_legitimate,
            ["IMP-008", "IMP-009", "IMP-010"],
            "Governance must not break legitimate function when controls stack.",
        ),
        _cross(
            "deny composes across control families",
            _deny_composes_across_families,
            ["IMP-009", "IMP-010"],
        ),
        _cross(
            "budget does not block calls under the cap",
            _budget_does_not_block_under_cap,
            ["IMP-008", "IMP-010"],
        ),
        _cross(
            "prompt-firewall and output-guard policies coexist",
            _prompt_and_output_policies_coexist,
            ["IMP-002"],
        ),
    ]
