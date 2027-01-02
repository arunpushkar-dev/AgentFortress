# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2027-01-02
- **Current stage:** Cycle 9 complete (local). **IMP-001–010 ✅ + FIX-001/002 ✅.** Cycle 9 shipped **IMP-010 — per-tool argument screening (ASI02)** and fixed **FIX-002** (a ruff failure the landing-page commit left on CI). Local validation green; **CI confirmation pending** for the IMP-010 push.
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** `c9ff180` (IMP-009), CI-green (run 53250868546). NOTE: the later landing-page commit `f30f75b` went **red** on CI (ruff F841 in a docs helper) — fixed by FIX-002 in the IMP-010 commit; awaiting that run's green.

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
- **IMP-009 — network egress enforcement (LLM02: exfiltration & SSRF, capability track)**: cycle-8 fresh research (OWASP Agentic Top 10 2026, CSA Muse egress-bypass note) flagged egress as a first-class security boundary. Verify-first found `execution.network_egress` declared in every profile + configured in all three shipped profiles but enforced ONLY in the onboarding sandbox, never at the running fortress's engine (`http_get` was "egress-gated later"). New `guardrails/checks/network_check.py` (appended to `DEFAULT_CHECKS`) enforces `deny`/`allowlist`/`scope-only` at the gate on tool-call + sandbox-URL destinations; default-deny, fail-closed, abstains on non-networked actions. Authorized scope threaded from `ScopeStore` via `SessionGuard`. 7 new offline tests; full suite 296 passed / 2 skipped; demo re-run green. SECURITY.md LLM02 row updated. Residual (documented): destination policy ≠ content inspection → layers with the Output Guard + sandbox proxy.
- **IMP-010 — per-tool argument screening (ASI02/LLM06, capability track)**: verify-first found `tools.per_tool_arg_validation` declared in every profile but read by no check — `tools_check` gated *which* tool runs, nothing gated argument *content* (registry `validate_args` is schema-only, post-gate). New `guardrails/checks/tool_args_check.py` (in `DEFAULT_CHECKS`) screens tool-call args at the gate when the flag is on: control/NUL bytes (any arg), path traversal/absolute/home/UNC paths (path-typed keys), oversize (>100k chars); recurses nested dict/list; fail-closed; abstains when off / non-tool-call / clean. 7 new offline tests; suite 303 passed/2 skipped; demo green. SECURITY.md ASI02 row updated.
- (The LinkedIn article series under `docs/articles/` predates this protocol and is not a backlog item. Article 4 — the Output Guard — was added this session alongside 1–3. The GitHub landing page / README was redesigned this session for a CEO-level audience with light-pastel graphics under `docs/assets/landing/`.)

## In-flight work
- **IMP-010 + FIX-002 pushed; CI confirmation pending.** Local validation complete (303
  passed / 2 skipped, ruff/black clean tree-wide, demo green). Awaiting the GitHub Actions
  run to confirm green (it also clears the red `f30f75b` landing-page run), then a
  checkpoint-note commit.

## Pending / next
- **Next `Improve` — continue the capability track via fresh discovery.** IMP-009
  closed the exfiltration leg; IMP-010 closed tool-argument screening. Remaining
  standing candidates for the next coverage-gap pick (re-research before choosing):
  onboarding **capability-drift detection** (re-inventory an imported agent and alert
  on new capabilities vs the sealed baseline); **human-in-the-loop approval routing**
  (surface `needs_approval` decisions to an operator queue end-to-end); **audit-ledger
  tail-truncation anchor** (external/signed head to close IMP-006's documented
  residual); optional **per-tool content denylist config** (extend IMP-010 with
  operator-defined, tenant-side argument patterns). Re-run PROTOCOL §14 steps 4–5 to
  validate/re-prioritise before implementing.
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
