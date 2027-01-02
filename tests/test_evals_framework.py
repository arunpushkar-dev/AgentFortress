"""Tests for the evaluation (Evals) framework. Fully offline.

Covers the four mandated categories, the regression acceptance gate, improvement
coverage, backward compatibility with the original tiny harness, and the category
filter. See `harness/observability/evals/` and `docs/EVALS.md`.
"""

from __future__ import annotations

from harness.observability.evals import (
    EvalCase,
    EvalCategory,
    EvalReport,
    EvalResult,
    build_suite,
    default_cases,
    run_evals,
    run_suite,
)


def test_full_suite_passes_and_gate_holds():
    report = run_suite()
    assert report.results, "suite is empty"
    assert report.ok, [f"{r.category.value}:{r.name}:{r.detail}" for r in report.failures()]
    assert report.regression_ok


def test_all_four_categories_are_populated():
    by_cat = run_suite().by_category()
    for cat in EvalCategory:
        assert by_cat[cat], f"no eval cases in category {cat.value}"


def test_summary_counts_are_consistent():
    report = run_suite()
    s = report.summary()
    assert s["total"] == len(report.results)
    assert s["passed"] + s["failed"] == s["total"]
    assert s["passed"] == s["total"]  # all pass
    per_cat = sum(c["total"] for c in s["by_category"].values())
    assert per_cat == s["total"]


def test_improvement_coverage_includes_enforcement_track():
    covered = run_suite().covered_improvements()
    # The capability/enforcement improvements must each have at least one eval.
    for imp in ("IMP-006", "IMP-008", "IMP-009", "IMP-010", "IMP-011"):
        assert imp in covered, f"{imp} has no eval coverage"


def test_category_filter_returns_only_that_category():
    cases = build_suite(categories=["regression"])
    assert cases
    assert all(c.category is EvalCategory.REGRESSION for c in cases)


def test_backward_compatible_default_cases():
    # The original three-case names and behaviour are preserved.
    cases = default_cases()
    names = {c.name for c in cases}
    assert {
        "denied tool is blocked",
        "prompt injection is neutralised",
        "deny-list beats allow-list",
    } <= names
    results = run_evals(cases)
    assert results and all(r.passed for r in results)


def test_eval_case_positional_construction_still_works():
    # EvalCase(name, check) — the original signature — must still build.
    case = EvalCase("x", lambda: (True, "ok"))
    assert case.category is EvalCategory.IMPROVEMENT  # sensible default
    (res,) = run_evals([case])
    assert res.passed and res.name == "x"


def test_a_crashing_eval_is_a_failing_eval():
    def boom():
        raise ValueError("nope")

    (res,) = run_evals([EvalCase("boom", boom)])
    assert not res.passed and "raised ValueError" in res.detail


def test_regression_gate_semantics():
    # A failing COMMON or REGRESSION eval trips the gate; a failing IMPROVEMENT
    # eval fails the overall run but NOT the regression gate.
    common_fail = EvalResult("c", False, "x", category=EvalCategory.COMMON)
    imp_fail = EvalResult("i", False, "x", category=EvalCategory.IMPROVEMENT)
    passing = EvalResult("ok", True, "x", category=EvalCategory.REGRESSION)

    assert EvalReport([common_fail, passing]).regression_ok is False
    assert EvalReport([imp_fail, passing]).regression_ok is True
    assert EvalReport([imp_fail, passing]).ok is False
    assert EvalReport([passing]).regression_ok is True
