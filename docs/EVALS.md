# The AgentFortress Evaluation (Evals) Framework

> **Evals are the acceptance gate for every improvement.** Testing proves code
> behaves; evals prove the *whole system* still upholds every guarantee it has ever
> made. No improvement is complete until its evals are defined, executed, and green —
> and **no improvement is accepted if it regresses previously established
> functionality, security controls, or architectural principles.**

This framework implements the mandate in
[`improvement/PROTOCOL.md` §10a](improvement/PROTOCOL.md). It is deterministic and
**fully offline** (no network, no model backend, no Docker), so it runs safely in
the test suite, on the CLI, and in CI.

- **Code:** [`harness/observability/evals/`](../harness/observability/evals/)
- **Tests:** [`tests/test_evals_framework.py`](../tests/test_evals_framework.py)
- **CLI:** `agentfortress evals [--category common|improvement|regression|cross]`
- **API:** `GET /api/evals`

---

## The four categories

Every improvement must satisfy all four. They answer four different questions.

| Category | Question it answers | Fails the regression gate? |
|---|---|---|
| **Common** | Is the fortress *as a whole* still sound? (functionality, security, compatibility, interoperability, performance, architectural integrity) | **Yes** |
| **Improvement-Specific** | Does *this* improvement meet its own objective, security goal and expected behaviour? | No (but fails the overall run) |
| **Regression** | Has an *already-established* guarantee been broken, weakened, disabled or loosened? | **Yes** |
| **Cross-Improvement** | Do improvements *conflict or interfere* when combined? | No (but fails the overall run) |

### 1. Common Evals — six dimensions, always applicable
Suite-wide invariants that hold regardless of which improvement is in flight:

- **Functionality** — config loads and validates; an allowed tool is allowed.
- **Security** — denied tools are blocked; prompt injection is neutralised;
  deny-list beats allow-list; a check that errors fails closed (denies).
- **Compatibility** — all shipped guardrail profiles validate; the legacy evals API
  is preserved.
- **Interoperability** — onboarding covers the named platforms (Claude Code, Codex,
  Antigravity) plus the generic detector (the Platform & Framework Independence
  invariant, PROTOCOL §16a).
- **Performance** — guardrail evaluation throughput stays within a generous budget
  (catches order-of-magnitude regressions without being flaky).
- **Architectural integrity** — deny-by-default (no vouching check ⇒ deny); every
  decision is audited; the `runtime` assembly point is present.

### 2. Improvement-Specific Evals — one per improvement
Each validates the guarantee a specific improvement introduced, e.g.:

| Improvement | Eval |
|---|---|
| IMP-003 supply-chain | lockfile is hash-pinned |
| IMP-006 audit ledger | hash chain verifies intact and detects tampering |
| IMP-007 OpenTelemetry | export is opt-in (no-op when disabled) |
| IMP-008 resource budgets (LLM10) | budget exhaustion denies |
| IMP-009 network egress (LLM02) | undeclared egress is denied |
| IMP-010 tool-arg screening (ASI02) | traversal denied, clean args allowed |
| IMP-011 platform independence | Antigravity analyzer registered and detects |

### 3. Regression Evals — lock in what was won
Assert that a later change did not silently undo an earlier guarantee — in **code**
and in shipped **configuration**:

- all control families stay wired into `DEFAULT_CHECKS` (no control dropped);
- per-tool argument validation is not disabled in any profile;
- network egress is never an implicit allow-all;
- a positive session cost cap is kept in every profile;
- deny-beats-allow precedence is preserved as control families are added.

### 4. Cross-Improvement Evals — coexistence
Detect conflicts and dependencies between improvements:

- stacked controls still **allow** a clean, legitimate call (governance must not
  break legitimate function);
- **deny composes** across families (a clean-argument call to a forbidden
  destination is still denied);
- budgets do not block a call while under the cap;
- the Prompt Firewall and Output Guard policies load together without conflict.

---

## The acceptance gate

`run_suite()` returns an `EvalReport` with two gates:

- **`report.ok`** — every eval passed. This is the bar to **accept** an improvement.
- **`report.regression_ok`** — no **Common** or **Regression** eval failed. If this
  is false the improvement is **rejected outright**, because it has broken a
  suite-wide invariant or an established capability.

```text
accept improvement  ⟺  report.ok is True
reject improvement  ⟸  report.regression_ok is False   (takes precedence)
```

`report.summary()` gives per-category counts and `covered_improvements()`; the CLI
prints the regression-gate verdict and the coverage count.

---

## How the framework evolves with AgentFortress

The framework is **not static** — it grows with every improvement so coverage stays
comprehensive:

1. When an improvement ships, add an **Improvement-Specific** eval for its objective
   in [`cases/improvements.py`](../harness/observability/evals/cases/improvements.py),
   tagged with its ID.
2. If the improvement establishes a guarantee that later work must not undo, add a
   **Regression** eval in
   [`cases/regression.py`](../harness/observability/evals/cases/regression.py).
3. If it adds a new platform/framework or changes system-wide behaviour, extend the
   relevant **Common** eval (usually interoperability or architecture) in
   [`cases/common.py`](../harness/observability/evals/cases/common.py).
4. If it interacts with existing controls, add a **Cross-Improvement** eval in
   [`cases/cross.py`](../harness/observability/evals/cases/cross.py).

No change to the framework core (`framework.py`) or the runner is needed — adding a
case is a local edit to one `cases/*.py` builder.

## Authoring an eval case

An eval case is a name + a **zero-argument check** returning `(passed, detail)`:

```python
from harness.observability.evals.framework import EvalCase, EvalCategory, EvalDimension

def _my_control_holds() -> tuple[bool, str]:
    from harness.config import load_settings
    from harness.guardrails import Action, GuardrailEngine
    prof = load_settings().guardrail_profiles["read-only"]
    d = GuardrailEngine().evaluate(Action.tool_call("bash"), prof)
    return d.effect == "deny", f"bash -> {d.effect}"

EvalCase(
    name="my control holds",
    check=_my_control_holds,
    category=EvalCategory.REGRESSION,
    improvements=("IMP-0XX",),
)
```

Rules for a good eval:

- **Offline and deterministic** — no network, no model backend, no Docker, no
  reliance on wall-clock timing beyond generous budgets. Use `tempfile` for any
  state. Imports go *inside* the check so importing the framework stays cheap.
- **A crash is a failure** — the runner catches exceptions and records them as a
  failing eval (fail-closed), so a check may assert freely.
- **Tag the improvement(s)** it defends so coverage stays traceable.
- **Repo-artifact checks** (e.g. a lockfile) skip gracefully (`passed=True`,
  `detail="n/a (not a repo checkout)"`) when AgentFortress is installed as a library
  outside a working tree — see `cases/_support.py::repo_root()`.

## Running

```bash
agentfortress evals                 # full suite, grouped by category + gate verdict
agentfortress evals --category regression
python -m pytest tests/test_evals_framework.py -q
curl -s localhost:8000/api/evals    # JSON, when the API is running
```

## Relationship to the test suite

The pytest suite and the eval suite are complementary. `pytest` exercises units and
integration paths in depth; the eval suite is the **cross-cutting, always-on
acceptance gate** that expresses the fortress's standing guarantees in one place and
is wired into `tests/test_evals_framework.py` so CI fails if any guarantee regresses.
Backward compatibility note: the original `default_cases()` / `run_evals()` API still
works and now maps onto the Common/security subset.
