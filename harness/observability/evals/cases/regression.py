"""Regression evals — an established guarantee must not be weakened or removed.

Where improvement-specific evals prove a control *works*, regression evals prove a
control has not been silently *turned off, loosened, or dropped* by a later change
— in code (the wired control families) and in the shipped configuration (the
profiles). A regression failure fails the acceptance gate outright.
"""

from __future__ import annotations

from harness.observability.evals.framework import EvalCase, EvalCategory

# Control families that must stay wired into the engine once established. Removing
# any one silently disables a whole class of enforcement.
_REQUIRED_CHECK_FAMILIES = {
    "tools_check",
    "tool_args_check",  # IMP-010
    "resources_check",  # IMP-008
    "input_check",
    "execution_check",
    "network_check",  # IMP-009
    "autonomy_check",
    "memory_check",
    "collaboration_check",
}

# Egress modes that are genuine boundaries (never an implicit allow-all).
_SAFE_EGRESS_MODES = {"deny", "scope-only", "allowlist"}


def _reg(name, check, improvements, description=""):
    return EvalCase(
        name=name,
        check=check,
        category=EvalCategory.REGRESSION,
        improvements=tuple(improvements),
        description=description,
    )


def _all_control_families_wired() -> tuple[bool, str]:
    from harness.guardrails.engine import DEFAULT_CHECKS

    present = {c.__module__.split(".")[-1] for c in DEFAULT_CHECKS}
    missing = _REQUIRED_CHECK_FAMILIES - present
    return not missing, (
        "all control families wired" if not missing else f"dropped: {sorted(missing)}"
    )


def _arg_validation_not_disabled() -> tuple[bool, str]:
    from harness.config import load_settings

    off = [
        name
        for name, p in load_settings().guardrail_profiles.items()
        if not p.tools.per_tool_arg_validation
    ]
    return not off, ("arg validation on everywhere" if not off else f"disabled in: {off}")


def _egress_never_allow_all() -> tuple[bool, str]:
    from harness.config import load_settings

    bad = [
        f"{name}={p.execution.network_egress.mode}"
        for name, p in load_settings().guardrail_profiles.items()
        if p.execution.network_egress.mode not in _SAFE_EGRESS_MODES
    ]
    return not bad, ("egress bounded in all profiles" if not bad else f"unbounded: {bad}")


def _cost_budget_still_enforced() -> tuple[bool, str]:
    from harness.config import load_settings

    # Every shipped profile must keep a positive session cost cap (the LLM10 floor).
    missing = [
        name
        for name, p in load_settings().guardrail_profiles.items()
        if not (p.resources.max_cost_usd_per_session > 0)
    ]
    return not missing, ("cost cap set in all profiles" if not missing else f"no cap: {missing}")


def _denylist_precedence_preserved() -> tuple[bool, str]:
    # With the full stack of controls wired, an explicit denylist entry must still
    # beat the allow-list (deny-beats-allow never regresses as families are added).
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine

    prof = load_settings().guardrail_profiles["pentest-active"]
    d = GuardrailEngine().evaluate(Action.tool_call("delete_dir"), prof)
    return d.effect == "deny", f"denylisted delete_dir -> {d.effect}"


def regression_cases() -> list[EvalCase]:
    return [
        _reg(
            "all control families stay wired",
            _all_control_families_wired,
            ["IMP-008", "IMP-009", "IMP-010"],
            "No shipped guardrail control family may be dropped from DEFAULT_CHECKS.",
        ),
        _reg(
            "per-tool arg validation not disabled",
            _arg_validation_not_disabled,
            ["IMP-010"],
        ),
        _reg(
            "network egress never allow-all",
            _egress_never_allow_all,
            ["IMP-009"],
        ),
        _reg(
            "session cost budget still enforced",
            _cost_budget_still_enforced,
            ["IMP-008"],
        ),
        _reg(
            "deny-beats-allow precedence preserved",
            _denylist_precedence_preserved,
            ["IMP-009", "IMP-010"],
        ),
    ]
