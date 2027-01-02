"""AgentFortress evaluation (Evals) framework.

Public surface. The original tiny harness exported ``EvalCase``, ``EvalResult``,
``run_evals`` and ``default_cases``; those names are preserved for backward
compatibility. The comprehensive framework adds the four mandated categories
(:class:`EvalCategory`), the common-eval dimensions (:class:`EvalDimension`), an
aggregated :class:`EvalReport` with the regression acceptance gate, and the suite
builders :func:`build_suite` / :func:`run_suite`.

See ``docs/EVALS.md`` for the framework guide and ``docs/improvement/PROTOCOL.md``
§10a for how it gates every improvement.
"""

from __future__ import annotations

from harness.observability.evals.framework import (
    EvalCase,
    EvalCategory,
    EvalDimension,
    EvalReport,
    EvalResult,
    build_suite,
    default_cases,
    run_evals,
    run_suite,
)

__all__ = [
    "EvalCase",
    "EvalResult",
    "EvalCategory",
    "EvalDimension",
    "EvalReport",
    "run_evals",
    "run_suite",
    "build_suite",
    "default_cases",
]
