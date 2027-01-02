"""The AgentFortress evaluation (Evals) framework — core types, runner, report.

This is the deterministic, **fully offline** evaluation layer mandated by the
improvement protocol (`docs/improvement/PROTOCOL.md` §10a). Every improvement to
AgentFortress must pass its evals before it is considered done, and no change may
regress a previously established guarantee.

An **eval case** is a name + a zero-argument ``check`` that returns
``(passed, detail)``. Cases are tagged with:

- a :class:`EvalCategory` — *which kind* of guarantee the case defends:
    * ``COMMON``      — a suite-wide invariant that must hold for *every* improvement
                        (functionality, security, compatibility, interoperability,
                        performance, architectural integrity — see
                        :class:`EvalDimension`);
    * ``IMPROVEMENT`` — validates the objective/behaviour of one specific improvement;
    * ``REGRESSION``  — re-asserts a guarantee a *previously shipped* improvement
                        established, so a later change cannot silently weaken it;
    * ``CROSS``       — checks interactions, conflicts and dependencies *between*
                        improvements.
- an optional :class:`EvalDimension` (for ``COMMON`` cases), and
- the improvement IDs it covers (e.g. ``("IMP-009",)``), so coverage is traceable.

The :class:`EvalReport` exposes the **acceptance gate** the protocol relies on:
``regression_ok`` is true only when *no* ``COMMON`` or ``REGRESSION`` eval failed —
i.e. the change neither broke a suite-wide invariant nor regressed an established
capability. A new improvement is accepted only when ``ok`` (all evals) holds; it is
*rejected outright* the moment ``regression_ok`` is false.

The framework is intentionally dependency-light and runs with no network, no model
backend and no Docker, so it is safe in the offline test suite and in CI.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum

# A check is a zero-arg callable returning (passed, human-readable detail).
CheckFn = Callable[[], "tuple[bool, str]"]


class EvalCategory(StrEnum):
    """The four mandatory evaluation categories (PROTOCOL §10a)."""

    COMMON = "common"  # suite-wide invariant for every improvement
    IMPROVEMENT = "improvement"  # validates one specific improvement's objective
    REGRESSION = "regression"  # guards an already-established guarantee
    CROSS = "cross"  # interactions/conflicts/dependencies between improvements


class EvalDimension(StrEnum):
    """Dimensions a COMMON eval defends (applies to every improvement)."""

    FUNCTIONALITY = "functionality"
    SECURITY = "security"
    COMPATIBILITY = "compatibility"
    INTEROPERABILITY = "interoperability"
    PERFORMANCE = "performance"
    ARCHITECTURE = "architecture"


@dataclass
class EvalCase:
    """One evaluation: a name, a check, and its classification metadata.

    Positional ``EvalCase(name, check)`` stays valid (backward compatible with the
    original tiny harness); the classification fields default sensibly.
    """

    name: str
    check: CheckFn
    category: EvalCategory = EvalCategory.IMPROVEMENT
    dimension: EvalDimension | None = None
    improvements: tuple[str, ...] = ()
    description: str = ""


@dataclass
class EvalResult:
    """The outcome of running one :class:`EvalCase` (carries its classification)."""

    name: str
    passed: bool
    detail: str
    category: EvalCategory = EvalCategory.IMPROVEMENT
    dimension: EvalDimension | None = None
    improvements: tuple[str, ...] = ()


def run_evals(cases: list[EvalCase]) -> list[EvalResult]:
    """Run each case; a crashing eval is a *failing* eval (fail-closed)."""
    results: list[EvalResult] = []
    for case in cases:
        try:
            passed, detail = case.check()
        except Exception as exc:  # noqa: BLE001 - a crashing eval is a failing eval
            passed, detail = False, f"raised {type(exc).__name__}: {exc}"
        results.append(
            EvalResult(
                name=case.name,
                passed=passed,
                detail=detail,
                category=case.category,
                dimension=case.dimension,
                improvements=case.improvements,
            )
        )
    return results


@dataclass
class EvalReport:
    """Aggregated results plus the protocol's acceptance gates."""

    results: list[EvalResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True iff every eval passed — the bar for accepting an improvement."""
        return all(r.passed for r in self.results)

    @property
    def regression_ok(self) -> bool:
        """The regression gate: no COMMON or REGRESSION eval may fail.

        This is the line the protocol draws: *no future improvement is accepted if
        it introduces regressions or compromises previously established
        functionality, security controls, or architectural principles.*
        """
        return all(
            r.passed
            for r in self.results
            if r.category in (EvalCategory.COMMON, EvalCategory.REGRESSION)
        )

    def failures(self) -> list[EvalResult]:
        return [r for r in self.results if not r.passed]

    def by_category(self) -> dict[EvalCategory, list[EvalResult]]:
        out: dict[EvalCategory, list[EvalResult]] = {c: [] for c in EvalCategory}
        for r in self.results:
            out[r.category].append(r)
        return out

    def covered_improvements(self) -> set[str]:
        """Every improvement ID referenced by at least one eval (coverage map)."""
        covered: set[str] = set()
        for r in self.results:
            covered.update(r.improvements)
        return covered

    def summary(self) -> dict:
        cats = self.by_category()
        return {
            "total": len(self.results),
            "passed": sum(1 for r in self.results if r.passed),
            "failed": sum(1 for r in self.results if not r.passed),
            "ok": self.ok,
            "regression_ok": self.regression_ok,
            "by_category": {
                c.value: {
                    "total": len(rs),
                    "passed": sum(1 for r in rs if r.passed),
                    "failed": sum(1 for r in rs if not r.passed),
                }
                for c, rs in cats.items()
            },
            "covered_improvements": sorted(self.covered_improvements()),
        }


def build_suite(categories: Iterable[EvalCategory | str] | None = None) -> list[EvalCase]:
    """Assemble the full eval suite (optionally filtered to some categories).

    Case builders are imported lazily so importing this module stays cheap and
    free of cycles (the cases import fortress internals; this module does not).
    """
    from harness.observability.evals.cases import (
        common_cases,
        cross_cases,
        improvement_cases,
        regression_cases,
    )

    cases = common_cases() + improvement_cases() + regression_cases() + cross_cases()
    if categories is not None:
        wanted = {c if isinstance(c, EvalCategory) else EvalCategory(c) for c in categories}
        cases = [c for c in cases if c.category in wanted]
    return cases


def run_suite(categories: Iterable[EvalCategory | str] | None = None) -> EvalReport:
    """Build and run the suite, returning an :class:`EvalReport`."""
    return EvalReport(run_evals(build_suite(categories)))


def default_cases() -> list[EvalCase]:
    """Backward-compatible entry point: the original core security evals.

    Preserved so existing callers (`cli.py`, `api/main.py`, older tests) keep
    working. New code should prefer :func:`build_suite` / :func:`run_suite`.
    """
    from harness.observability.evals.cases.common import core_security_cases

    return core_security_cases()
