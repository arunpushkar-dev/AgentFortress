# AgentFortress — Improvement Backlog

Prioritized To-Do List per [`PROTOCOL.md`](PROTOCOL.md) §7. This is the persistent,
version-controlled source of truth for the improvement process.

- **Status values:** `proposed` (unvalidated draft) · `researched` · `in-progress` · `blocked` · `done`
- **Priority:** P0 critical · P1 high · P2 medium · P3 low
- Items below are **provisional drafts seeded from direct repo inspection**. They
  are *not yet research-validated*; the first `Improve` cycle (PROTOCOL §14 steps
  4–5) will validate, refine, reprioritize, and begin implementation of the
  highest-priority eligible item.

## Summary

| Metric | Count |
|---|---|
| Total items | 7 |
| Done | 0 |
| In progress | 0 |
| Proposed (unvalidated) | 7 |

---

## Backlog

### IMP-001 — CI pipeline (tests · lint · format gates) — **P1** — `proposed`
- **Gap:** No `.github/workflows/`. The project defines quality gates (`pytest -q`, `ruff`, `black`) in CLAUDE.md but nothing enforces them on push/PR, so regressions can land silently.
- **Proposed:** GitHub Actions workflow running the offline test suite, `ruff check`, and `black --check` on push and PR, Python 3.11+. Fail the build on any gate.
- **Justification:** Reliability, maintainability, enterprise readiness (PROTOCOL §2, §16). Deterministic enforcement of existing standards.
- **Acceptance criteria:** Workflow runs on push/PR; all three gates execute offline (no network/keys/Docker per CLAUDE.md); green on current `main`; red if a test/lint/format check fails.
- **Testing:** Validate by introducing a deliberate lint/test failure on a scratch branch and confirming the build goes red (then revert).
- **Dependencies:** none. **Risks:** none material.

### IMP-002 — Public-repo governance: LICENSE · SECURITY.md · CONTRIBUTING.md — **P1** — `proposed`
- **Gap:** Public repo has no `LICENSE` (default = all rights reserved → legally unusable by others), no responsible-disclosure policy, no contribution guide.
- **Proposed:** Add an OSS LICENSE (choice to confirm with the user — see STATE open question), a `SECURITY.md` vulnerability-disclosure policy (private reporting channel), and `CONTRIBUTING.md` (setup, test/lint commands, FTE-authoring rules).
- **Justification:** Adoption blocker + responsible disclosure for a security product (PROTOCOL §2, §13).
- **Acceptance criteria:** Files present and accurate; SECURITY.md names a reporting channel; CONTRIBUTING reflects actual commands; license choice confirmed.
- **Dependencies:** License selection (needs user decision). **Risks:** license choice is hard to reverse once third parties rely on it → confirm before committing.

### IMP-003 — Supply-chain hardening: lock + audit dependencies (ASI04) — **P1** — `proposed`
- **Gap:** `requirements.txt` uses version *ranges* (`>=,<`), not exact pins or hashes; no automated vulnerability scanning. The file itself cites ASI04 (supply chain) as the concern.
- **Proposed:** Generate a hash-locked constraints/lock file (e.g. `pip-compile` → `requirements.lock` with `--generate-hashes`); add `pip-audit` to CI; enable Dependabot. Keep the human-readable `requirements.txt` as the top-level spec.
- **Justification:** Directly strengthens the ASI04 control the project already claims (PROTOCOL §9, §16; defence in depth).
- **Acceptance criteria:** Reproducible install from the lock file; CI fails on a known-vuln dependency; offline test suite still green.
- **Dependencies:** IMP-001 (CI) for the audit step. **Risks:** over-tight pins can break installs → validate a clean install.

### IMP-004 — Secrets scanning in CI (defence in depth) — **P2** — `proposed`
- **Gap:** `.gitignore` protects `.env`/credentials, but nothing actively prevents an accidental secret commit.
- **Proposed:** Add `gitleaks` (or equivalent) to CI and as an optional pre-commit hook.
- **Justification:** PROTOCOL §9 ("never commit secrets") enforced mechanically rather than by discipline alone.
- **Acceptance criteria:** CI flags a planted test secret on a scratch branch; clean on `main`.
- **Dependencies:** IMP-001. **Risks:** false positives → tune allowlist.

### IMP-005 — Real Docker sandbox conformance validator for onboarding — **P2** — `proposed`
- **Gap:** Onboarding conformance uses `NullSandboxValidator` (static only); dynamic discovery (real DNS/model/tool/file/process activity) is a documented limitation (`docs/AGENT_ONBOARDING.md`).
- **Proposed:** Implement a Docker-backed `SandboxValidator` (built on `harness.environment`, no prod secrets/db/network/host) as a pluggable hook, keeping CI offline by default.
- **Justification:** Closes a stated gap; strengthens isolation guarantees (PROTOCOL §16; least privilege, trust boundaries).
- **Acceptance criteria:** Live validator runs an imported agent in an isolated container with egress control; offline default unchanged; tests remain offline.
- **Dependencies:** Docker available in the target env. **Risks:** must never run imported code outside the sandbox → fail closed.

### IMP-006 — Tamper-evident audit ledger (hash chaining) — **P2** — `proposed` *(verify current impl first)*
- **Gap:** The audit ledger is append-only, but needs confirmation of tamper-evidence (per-entry hash chaining) for enterprise auditability. **To be verified against `harness/observability/audit.py` during research.**
- **Proposed:** If absent, add a hash chain (each entry commits to the previous) + a `verify` command; if present, document and test it.
- **Justification:** Accountability/auditability (PROTOCOL §16); supports ASI10/non-repudiation.
- **Acceptance criteria:** Any post-hoc edit/reorder of the ledger is detectable; `audit verify` passes on an intact ledger and fails on a mutated one.
- **Dependencies:** none. **Risks:** must stay append-only and offline-testable.

### IMP-007 — OpenTelemetry export for observability — **P3** — `proposed`
- **Gap:** Metrics/traces exist internally; no standard export path for enterprise monitoring stacks.
- **Proposed:** Optional OTel exporter for traces/metrics behind config (off by default).
- **Justification:** Operational efficiency/observability for enterprise deployment (PROTOCOL §2).
- **Acceptance criteria:** When enabled, traces/metrics reach an OTel collector; disabled by default; no overhead when off.
- **Dependencies:** none. **Risks:** keep optional to avoid dependency bloat.
