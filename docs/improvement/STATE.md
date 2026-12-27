# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2026-12-27
- **Current stage:** Cycle 7 complete. **ENTIRE BACKLOG DONE: IMP-001–008 ✅ + FIX-001 ✅.** Hygiene + capability track both complete. Clean checkpoint (CI confirmation of the IMP-008 commit pending).
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** set by the IMP-008 commit below. IMP-007 CI-confirmed green (run 52150903711). IMP-008 validated: full suite green (291 tests), ruff/black clean tree-wide; new budget tests pass.

## Completed improvements
- **IMP-001 — CI pipeline & Dependabot** (`57e6a81`, prereq `8a5f27a`). Validated green: run 52059285018.
- **FIX-001 — declare `python-multipart`** (`e1f9368`). CI-caught undeclared runtime dep. Validated green: run 52061507949.
- **IMP-002 — governance**: `SECURITY.md` + `CONTRIBUTING.md` (`13a63a4`) + **BSL 1.1 `LICENSE`** (anti-competition grant, → Apache-2.0 on 2030-12-27, `10c93b8`) + pyproject/README. GitHub private vulnerability reporting enabled.
- **IMP-003 — supply-chain hardening (ASI04)**: `requirements.lock` (universal, exact-pinned, hash-verified — 53 pkgs / 1159 hashes via `uv pip compile --universal --python-version 3.11 --generate-hashes`); CI `quality` job installs with `--require-hashes`; new `supply-chain` job runs `pip-audit`; Dockerfile builds from the lock; CONTRIBUTING documents regen. Validated: clean install on fetched CPython 3.11.18 → full pytest suite green; `pip-audit` → no known vulnerabilities.
- **IMP-004 — secret scanning in CI**: `secret-scan` job runs gitleaks v8.30.1 over full history (fail-closed, redacted), using the MIT binary (pinned + checksum-verified) not the commercial action; `.gitleaks.toml` narrow allowlist (path+regex, `condition="AND"`); CONTRIBUTING documents local scan + pre-commit hook. Validated locally via pinned Docker image: main clean (RC 0); planted secret caught (RC 1); AND-scoping confirmed.
- **IMP-006 — tamper-evident audit ledger**: per-entry hash chain (`prev` + SHA-256 `hash`, GENESIS-anchored) in `harness/observability/audit.py`; `verify()`/`verify_records()` → `VerificationResult`; CLI `audit --verify` (exit 0/1). Detects edits/reorder/mid-deletion; tail-truncation noted as future work. Dependency-leaf preserved. 5 new offline tests; CI green (run 52148694439).
- **IMP-005 — Docker sandbox conformance validator**: verify-first found it already implemented+wired (`DockerSandboxValidator`, egress proxy, API). Closed real gaps: corrected stale `docs/AGENT_ONBOARDING.md` (was "unsupported") and added the first LIVE, opt-in integration test (`AGENTFORTRESS_LIVE_SANDBOX_TESTS=1`): imported agent booted in container; proxy observed+denied an undeclared host; mismatch flagged. CI green (run 52149887077); suite stays offline (skips without the flag).
- **IMP-007 — optional OpenTelemetry export**: `harness/observability/otel.py` (`build_exporter` + `OtelExporter`) ships a `session` span (metrics as attributes) + child spans over OTLP/HTTP. Off by default (`OtelConfig`/`observability.otel`), no core dep (opt-in `agentfortress[otel]` extra), lazy import, graceful no-op. Wired via `SessionObserver.flush()` + API `_run_session`. 6 new tests (emission via importorskip/in-memory exporter).
- **IMP-008 — session resource budgets (LLM10, capability track)**: research found LLM10 the one declared-but-unenforced control (`max_cost_usd_per_session` promised, never enforced). Enforced cost + opt-in token/wall-clock caps at the gate (`resources_check`, audited) and as a pre-model-call loop stop (`SessionGuard.budget_status` → `resource_budget`). Live metrics threaded via runtime. 4 new offline tests; offline suite unaffected (cost=0). SECURITY.md LLM10 row corrected.
- (The LinkedIn article series under `docs/articles/` predates this protocol and is not a backlog item.)

## In-flight work
- None. Cycle 7 closed cleanly; IMP-008 CI confirmation pending on push.

## Pending / next
- **BACKLOG EXHAUSTED.** All 8 planned items (IMP-001–008) + FIX-001 are done and
  CI-green; hygiene and the capability track are both complete. There is no queued
  work. A future `Improve` should begin by **re-running discovery/research** (PROTOCOL
  §7/§14 steps 4–5) to propose the next backlog from the current state — the earlier
  IMP-008 research also surfaced further candidate guardrails worth proposing then:
  egress allow-listing (SSRF/exfil), per-tool argument injection screening,
  onboarding capability-drift detection, human-in-the-loop approval routing, and a
  tail-truncation anchor for the audit ledger (external/signed head).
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
