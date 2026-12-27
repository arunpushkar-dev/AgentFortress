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
| Done | 3 |
| In progress / partial | 0 |
| Proposed (unvalidated) | 4 |
| Unplanned defects fixed (CI-caught) | 1 |

---

## Backlog

### IMP-001 — CI pipeline (tests · lint · format gates) — **P1** — `done` ✅
- **Gap:** No `.github/workflows/`. The project defines quality gates (`pytest -q`, `ruff`, `black`) in CLAUDE.md but nothing enforced them on push/PR, so regressions could land silently.
- **Delivered:** `.github/workflows/ci.yml` runs `ruff check`, `black --check`, and the offline `pytest` suite on push/PR to `main`, matrix py3.11 & py3.12. Security-hardened per research: actions SHA-pinned (Scorecard Pinned-Dependencies), top-level `permissions: contents: read` (Token-Permissions), `concurrency` cancel-in-progress. Added `.github/dependabot.yml` (github-actions + pip ecosystems) to keep SHA pins current.
- **Research refs:** GitHub Actions secure-use docs; OpenSSF Scorecard (Pinned-Dependencies, Token-Permissions); GitHub 2026 Actions security roadmap.
- **Acceptance criteria:** ✅ runs on push/PR; ✅ all three gates offline (no network/keys/Docker); ✅ green on `main`; gate fails the build on any lint/format/test failure.
- **Validation evidence:** baseline verified locally (272 tests pass, ruff clean, black fixed); first CI run **success** — https://github.com/arunpushkar-dev/AgentFortress/actions/runs/52059285018 (py3.11 + py3.12).
- **Commits:** `8a5f27a` (prereq: black-fix react.py), `57e6a81` (CI + Dependabot).
- **Dependencies:** none. **Risks/limitations:** actionlint not run (YAML + structure validated manually; live run is the proof). SHA pins require Dependabot (configured) to stay current.

### IMP-002 — Public-repo governance: LICENSE · SECURITY.md · CONTRIBUTING.md — **P1** — `done` ✅
- **Gap:** Public repo had no `LICENSE` (default = all rights reserved → legally unusable), no responsible-disclosure policy, no contribution guide.
- **Delivered:**
  - ✅ `SECURITY.md` — responsible-disclosure policy. **Enabled GitHub private
    vulnerability reporting** on the repo (API `PUT …/private-vulnerability-reporting`
    → `enabled: true`) so the "Report a vulnerability" channel the policy cites is
    real. No private contact details committed to the public repo.
  - ✅ `CONTRIBUTING.md` — setup, the exact CI quality gates, and the non-negotiable
    architecture rules (generic harness, portable FTEs, least agency, code-enforced
    security, offline-testable). Commands verified against the repo.
  - ✅ `LICENSE` — **Business Source License 1.1** (user chose source-available).
    Licensor `arunpushkar-dev`; **Additional Use Grant: anti-competition** (production
    use allowed except offering a competing hosted/managed service); **Change Date
    2030-12-27 → Apache-2.0**. Added `license = {file="LICENSE"}` to `pyproject.toml`
    and a License section to `README.md`. Editable install re-verified.
- **Acceptance criteria:** ✅ all three files present, accurate; reporting channel
  real (private reporting enabled); license chosen & applied consistently.
- **Commits:** SECURITY.md + CONTRIBUTING.md (`13a63a4`); LICENSE + pyproject + README (this commit).
- **Open parameter:** Licensor is the GitHub handle `arunpushkar-dev`; swap for a
  legal name/entity if desired (one-line edit).

### IMP-003 — Supply-chain hardening: lock + audit dependencies (ASI04) — **P1** — `done` ✅
- **Gap:** `requirements.txt` used version *ranges*, not exact pins or hashes; no automated vulnerability scanning. (FIX-001 showed this caused non-deterministic builds.)
- **Delivered:**
  - **`requirements.lock`** — universal, exact-pinned, **hash-verified** (53 packages, 1159 hashes), generated with `uv pip compile --universal --python-version 3.11 --generate-hashes`. `requirements.txt` kept as the human-readable spec.
  - **CI** now installs with `pip install --require-hashes -r requirements.lock` (+ editable `--no-deps`); new **`supply-chain` job runs `pip-audit`** against the lock.
  - **Dockerfile** installs from the lock (`--require-hashes`) for reproducible, integrity-verified images.
  - `CONTRIBUTING.md` documents the regen/audit workflow.
- **Research refs:** pip-tools/uv `--generate-hashes` + pip hash-checking mode; OpenSSF Scorecard Pinned-Dependencies; pip-audit (OSV/PyPI advisory DB).
- **Acceptance criteria:** ✅ reproducible install from the lock; ✅ CI audits deps (fails on a known-vuln); ✅ offline suite green.
- **Validation evidence:** chose `uv` because local Python is 3.14/3.10 (≠ CI's 3.11/3.12) — a 3.14-generated lock would be unsafe. uv fetched real **CPython 3.11.18**; clean `--require-hashes` install from the lock + editable → **full suite passed (pytest exit 0)**; **`pip-audit`: no known vulnerabilities**. CI run: see commit below (quality 3.11/3.12 + supply-chain).
- **Dependencies:** IMP-001 (CI). **Risks/limitations:** lock regeneration requires `uv` (documented); CI/Docker *install* path uses plain pip. Lock-staleness vs `requirements.txt` not auto-checked in CI (Dependabot/pip covers drift).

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

---

## Unplanned defects fixed (surfaced during the cycle)

### FIX-001 — Missing runtime dependency `python-multipart` — `done` ✅
- **Found by:** IMP-001 CI, on its 2nd run (non-deterministic: present via transitive/cache on run 1, absent on run 2) — `tests/test_api.py` failed at collection with `RuntimeError: Form data requires "python-multipart"`.
- **Root cause:** `api/main.py` uses FastAPI `File`/`Form`/`UploadFile` (`/api/agents/import`) but `python-multipart` was never declared in `requirements.txt`.
- **Fix:** add `python-multipart>=0.0.18,<0.1` (floor clears a known DoS advisory). (`e1f9368`)
- **Validation:** local suite green; CI green on py3.11 & 3.12 — run 52061507949.
- **Note:** concrete evidence of IMP-001's value *and* of why IMP-003 (hash-locked deps) matters — undeclared/transitive deps cause non-deterministic builds.

---

### IMP-007 — OpenTelemetry export for observability — **P3** — `proposed`
- **Gap:** Metrics/traces exist internally; no standard export path for enterprise monitoring stacks.
- **Proposed:** Optional OTel exporter for traces/metrics behind config (off by default).
- **Justification:** Operational efficiency/observability for enterprise deployment (PROTOCOL §2).
- **Acceptance criteria:** When enabled, traces/metrics reach an OTel collector; disabled by default; no overhead when off.
- **Dependencies:** none. **Risks:** keep optional to avoid dependency bloat.
