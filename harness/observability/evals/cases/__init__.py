"""Eval case builders, one module per category.

Each builder returns a list of :class:`~harness.observability.evals.framework.EvalCase`.
Adding coverage for a new improvement is a local edit here — append a case to the
relevant builder — with no change to the framework or the runner.
"""

from __future__ import annotations

from harness.observability.evals.cases.common import common_cases
from harness.observability.evals.cases.cross import cross_cases
from harness.observability.evals.cases.improvements import improvement_cases
from harness.observability.evals.cases.regression import regression_cases

__all__ = [
    "common_cases",
    "improvement_cases",
    "regression_cases",
    "cross_cases",
]
