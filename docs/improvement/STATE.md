# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2026-12-27
- **Current stage:** Cycle 4 complete. IMP-001 ✅, IMP-002 ✅ (incl. BSL LICENSE), FIX-001 ✅, IMP-003 ✅, IMP-004 ✅, IMP-006 ✅. Clean checkpoint (CI confirmation of the IMP-006 commit pending).
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** set by the IMP-006 commit below (prior green: `a2e093b`/run 52143147284). IMP-006 validated locally: full suite green (286 tests), ruff/black clean, manual CLI verify intact→0 / tampered→1.

## Completed improvements
- **IMP-001 — CI pipeline & Dependabot** (`57e6a81`, prereq `8a5f27a`). Validated green: run 52059285018.
- **FIX-001 — declare `python-multipart`** (`e1f9368`). CI-caught undeclared runtime dep. Validated green: run 52061507949.
- **IMP-002 — governance**: `SECURITY.md` + `CONTRIBUTING.md` (`13a63a4`) + **BSL 1.1 `LICENSE`** (anti-competition grant, → Apache-2.0 on 2030-12-27, `10c93b8`) + pyproject/README. GitHub private vulnerability reporting enabled.
- **IMP-003 — supply-chain hardening (ASI04)**: `requirements.lock` (universal, exact-pinned, hash-verified — 53 pkgs / 1159 hashes via `uv pip compile --universal --python-version 3.11 --generate-hashes`); CI `quality` job installs with `--require-hashes`; new `supply-chain` job runs `pip-audit`; Dockerfile builds from the lock; CONTRIBUTING documents regen. Validated: clean install on fetched CPython 3.11.18 → full pytest suite green; `pip-audit` → no known vulnerabilities.
- **IMP-004 — secret scanning in CI**: `secret-scan` job runs gitleaks v8.30.1 over full history (fail-closed, redacted), using the MIT binary (pinned + checksum-verified) not the commercial action; `.gitleaks.toml` narrow allowlist (path+regex, `condition="AND"`); CONTRIBUTING documents local scan + pre-commit hook. Validated locally via pinned Docker image: main clean (RC 0); planted secret caught (RC 1); AND-scoping confirmed.
- **IMP-006 — tamper-evident audit ledger**: per-entry hash chain (`prev` + SHA-256 `hash`, GENESIS-anchored) in `harness/observability/audit.py`; `verify()`/`verify_records()` → `VerificationResult`; CLI `audit --verify` (exit 0/1). Detects edits/reorder/mid-deletion; tail-truncation noted as future work. Dependency-leaf preserved. 5 new offline tests; manual CLI verify confirmed.
- (The LinkedIn article series under `docs/articles/` predates this protocol and is not a backlog item.)

## In-flight work
- None. Cycle 4 closed cleanly; IMP-006 CI confirmation pending on push.

## Pending / next
- **Next `Improve` (cycle 5) will start with:** **IMP-005 (Docker sandbox
  conformance validator for onboarding)** — P2, heavier (external Docker dep). Build
  a Docker-backed `SandboxValidator` (on `harness.environment`, no prod
  secrets/db/network/host) as a pluggable hook; **offline default must stay
  unchanged** and tests must remain offline; imported code never runs outside the
  sandbox (fail closed).
- **Then:** IMP-007 (OTel) → IMP-008 (ASI coverage-gap research → new guardrail,
  the capability track; gated behind all hygiene above).
- **Capability track (user decision 2026-12-27):** after the hygiene backlog above
  is complete, run **IMP-008** — an ASI coverage-gap research pass that *picks* (not
  pre-picks) the highest-value **new guardrail/feature** to grow the fortress's
  security capabilities, then ships it to full DoD. Hygiene leads because it is
  P1/P2 and release-blocking; the capability track adds enforcement inside the
  fortress.
- **Blocked:** none. (IMP-002 LICENSE resolved: BSL 1.1, anti-competition grant.)

## Key decisions / notes
- The offline guarantee is a hard constraint (CLAUDE.md): tests, `demo`, and CI-relevant paths must stay offline (ScriptedLLMClient + LocalSandboxRunner); never require live backends or Docker in a test.
- Tenant/domain logic must never enter `harness/` — it belongs in `ftes/`.
- Precedence everywhere is tighten-only; fail-closed; deny-beats-allow.

## Open questions for the user (non-blocking)
- **License choice (IMP-002):** which OSS license? (MIT = permissive/simplest adoption; Apache-2.0 = permissive + explicit patent grant, common for security tooling; or keep source-available/all-rights-reserved for now to preserve pre-launch control.) Default recommendation: **Apache-2.0**, unless you prefer to hold the license until public launch.

## Risks / blockers
- No external blockers at present.
- Execution is session-bound: work proceeds only while this environment is active. State is committed to GitHub so any interruption loses minimal progress.
