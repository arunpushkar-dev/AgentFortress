# Changelog

All notable improvements to AgentFortress are recorded here, per
[`PROTOCOL.md`](PROTOCOL.md) §13. Format follows [Keep a Changelog](https://keepachangelog.com/);
this project is pre-1.0 and versioning is not yet tagged.

## [Unreleased]

### Added
- **IMP-011 (slice 5) — canonical FTE-manifest normalisation.** The final onboarding
  step: turn an imported foreign agent into a **first-class, portable AgentFortress FTE**.
  New `harness/onboarding/manifest_gen.py` builds, from the analysis + the operator's
  approvals, a valid `agentfortress/v1` / `AIFTE` manifest (the same contract a
  hand-written `ftes/<name>/agent.yaml` uses). Two invariants hold **by construction**:
  **deny-by-default / least agency** — `tools.allow` is derived only from the
  operator-*approved* capabilities through an explicit, conservative capability→tool table
  (a fresh import grants nothing), then intersected with the chosen profile's own
  allow-list so the manifest can never request a tool the profile forbids (the fortress
  rule: an FTE's `tools.allow` ⊆ its profile's `tools.allow`), with collaboration off by
  default; and **generic, never tenant-coupled** — the guardrail profile is chosen by
  *shape* (the narrowest available profile whose allow-list covers the needed tools), so no
  tenant profile name is hardcoded in `harness/`. The manifest is written under the agent's
  runtime config dir (`fte-manifest.yaml`, never under the sealed `original/`) on approve,
  update-apply and rollback — best-effort (it is additive; a failure is audited as
  `manifest_generation_failed` and never blocks governance) — and served read-only at
  `GET /api/agents/{id}/manifest`. This completes proposed-approach item #3
  (capability/config normalisation → canonical FTE manifest); with slices 1–5 **every
  eventual IMP-011 acceptance criterion is met**. 8 new tests (each validated through the
  **real** `FTEManifest` loader) + 1 IMP-011 improvement eval (33 evals now). Full suite
  361 passed / 2 skipped. `docs/AGENT_ONBOARDING.md` gains a "Normalisation — the canonical
  FTE manifest" section.
- **IMP-011 (slice 4) — per-framework execution adapters (functionality preservation
  at launch).** Detection says *what* an imported agent is; this adds the adapters that
  say *how to run it* while governing it from the outside — **preserving its behaviour**,
  per framework. New `harness/onboarding/execution.py` ships a **drop-in**
  `DEFAULT_EXECUTION_ADAPTERS` registry (the same extension pattern as `default_analyzers()`
  and `DEFAULT_CHECKS`): `ExecutionKind` (`prompt` / `executable`), an `ExecutionProfile`
  carrying each prompt framework's `instruction_globs` (the agent's OWN files that compose
  its system prompt), and `execution_profile(analysis)` which resolves the launch plan —
  framework-name match is authoritative over runtime-alias, a runnable language
  (python/node/…) is EXECUTABLE, and an unknown agent is driven as a generic prompt agent
  rather than left unrunnable. `docker_gen.is_prompt_based()` and the in-container prompt
  driver now **consult the registry** instead of hardcoding `claude_code`/`codex`, and the
  runner passes the adapter's globs into the container via `AF_INSTRUCTION_GLOBS` (the
  driver keeps its built-in default set as a fallback). This fixes a concrete gap left by
  slice 1: an imported **Google Antigravity** agent was classified non-prompt, fell through
  to a generic base image with no driver (unrunnable), and — even if driven — the Claude
  Code / Codex file set would have silently dropped its `.agents/skills/**/SKILL.md`
  skills; it now launches as a prompt agent loading `AGENTS.md` **and** its skills. Adding a
  new framework's launch behaviour is an appended adapter — **no `harness/` internals
  change** (PROTOCOL §16a). 10 new execution tests + 4 parametrized per-framework
  execution-plan regressions in the interop harness + 1 IMP-011 improvement eval (32 evals
  now). Full suite 353 passed / 2 skipped. `docs/AGENT_ONBOARDING.md` gains an "Execution —
  launching a governed agent" section.
- **IMP-011 (slice 3) — adopt-an-agent-update path (stage → review → apply +
  carry-forward + rollback).** Completes the two-way update story: an imported agent's
  new version can now be **safely adopted** (or rolled back) under governance instead of
  delete-and-reimport, which reset all approvals. Adds **versioned sealed storage** — the
  live sealed copy stays at `original/`, a candidate is staged under `staging/`, and prior
  versions are archived read-only under `versions/<seq>/` (`ImportTransaction.version_seq`;
  `paths.py` helpers). Four new `ImportController` methods: `stage_update()` (seal the
  candidate, return its drift vs the live baseline, **never touch the live source/record**),
  `apply_update()` (adopt — **fail-closed**: a widening update is refused unless the operator
  passes `acknowledge_drift`; **deny-by-default carry-forward**: approvals/enables for
  *unchanged* capabilities and skills carry over, while anything the drift added or changed
  stays denied/disabled unless explicitly approved here; the prior version is archived
  byte-identical as a rollback point), `list_versions()`, and `rollback()` (restore any
  archived version — itself reversible, since the current live version is archived first).
  The imported source is never modified — each version is a distinct sealed tree, so
  `verify_integrity` holds after both apply and rollback. New audit events
  `update_staged` / `update_applied` / `update_apply_refused` / `update_rolled_back`.
  Surfaced over the API: `POST /api/agents/{id}/update` (stage, same upload shapes as
  import), `POST …/update/apply`, `GET …/versions`, `POST …/rollback`; the upload
  materialization is factored into a shared `_materialize_upload` helper. 4 new adopt tests
  (339 passed / 2 skipped) + 1 IMP-011 improvement eval (31 evals, gates green).
  `docs/AGENT_ONBOARDING.md` gains an adopt/rollback lifecycle section.
- **IMP-011 (slice 2) — two-way update-safety drift detection.** Implements the
  "two-way update safety" half of the Platform & Framework Independence invariant
  (PROTOCOL §16a). New `harness/onboarding/drift.py` projects an analysis onto a
  **governance surface** (capabilities, tools, network destinations, models,
  skills+hashes, framework, risk, package hash) and diffs two surfaces into a
  `DriftReport` with the safety-critical `widens_governance` / `requires_reapproval`
  flags (deny-by-default for drift — new capabilities are never auto-carried across an
  update). Two read-only, fail-closed controller methods use it, **without modifying the
  sealed source or the record**: `diff_update()` analyses a candidate new version in a
  throwaway quarantine vs the sealed baseline (agent-update safety), and
  `recheck_agent()` re-analyses the sealed source with the current analyzers vs the
  stored baseline (fortress-update safety), surfaced as `GET /api/agents/{id}/recheck`.
  Every recheck/diff is audited (`update_drift_detected` / `update_no_drift`). 7 new
  drift tests + a per-framework `recheck`-stability regression across the interop
  fixtures + an IMP-011 improvement eval (30 evals now). Full suite 335 passed / 2
  skipped. `docs/AGENT_ONBOARDING.md` updated.
- **IMP-012 — comprehensive Evaluation (Evals) framework + mandatory protocol gate**
  (user request, 2027-01-02). A single, versioned, **fully offline** eval framework
  (`harness/observability/evals/`) with the four mandated categories: **Common**
  (suite-wide invariants across functionality, security, compatibility,
  interoperability, performance, architectural integrity), **Improvement-Specific**
  (per-improvement objective/behaviour), **Regression** (an established guarantee must
  not be weakened/disabled/dropped — in code *and* config), and **Cross-Improvement**
  (conflicts, interactions, dependencies between improvements). `EvalReport` exposes
  the acceptance gate: `ok` (all pass) and `regression_ok` (no Common/Regression
  failure) — **a change that trips the regression gate is rejected outright.** Coverage
  is traceable (each eval tags the improvement IDs it defends; `covered_improvements()`
  reports the map). The original `default_cases()`/`run_evals()` API is preserved; the
  CLI gains `agentfortress evals [--category ...]` with a grouped table + gate verdict;
  `/api/evals` returns category/dimension/coverage. 29 evals ship (13 common / 7
  improvement / 5 regression / 4 cross), all green, covering IMP-002/003/006/007/008/
  009/010/011. `docs/improvement/PROTOCOL.md` updated — new **§10a** makes defining,
  executing and passing all four categories **mandatory before any improvement is
  done** (§8/§14/§15/§16 wired through); new guide [`docs/EVALS.md`](../EVALS.md). 10
  new framework tests (`tests/test_evals_framework.py`). Full suite 324 passed / 2
  skipped.
- **IMP-011 (slice 1) — Google Antigravity analyzer + per-framework interop/regression
  harness.** First self-contained slice of the platform/framework-agnostic import
  invariant. `harness/onboarding/analyzers/antigravity.py` (`AntigravityAnalyzer`,
  registered in `analyzers/__init__.py::default_analyzers()` — **no `harness/` internals
  changed**) statically onboards Google Antigravity agents: detects them by `.agents/`
  layout or a `type: antigravity` / `base_agent` / `agent_config` / `allowed_tools`
  manifest; derives skills from `.agents/skills/<name>/SKILL.md`, a model dependency
  (inferring the `google` provider for `gemini`/`antigravity` models), `antigravity:<tool>`
  tool dependencies + `tool.invoke` capabilities from `allowed_tools`, and network
  dependencies from an `environment.network` allowlist; flags dangerous governance —
  wildcard tool grants (`ANTIGRAVITY_WILDCARD_TOOLS`) and absent egress policy
  (`ANTIGRAVITY_NO_EGRESS_POLICY`) — all without modifying imported source. New
  `tests/test_interop_frameworks.py` is a standing per-framework harness: it parametrizes
  import + source-immutability + deny-by-default across LangGraph / Claude Code / Codex /
  Antigravity fixtures and asserts every named platform has a drop-in analyzer. +12
  offline tests (303 → 315 passed / 2 skipped); ruff + black clean. `docs/AGENT_ONBOARDING.md`
  updated (Antigravity section + detected-frameworks list). Remaining IMP-011 slices:
  execution-level functionality-preservation adapters, deeper per-framework config
  generation, two-way update-safety diffing.
- **Platform & Framework Independence — permanent architectural invariant** (user
  request, 2027-01-02). Codified that AgentFortress must import, integrate and govern
  agents from *any* platform/framework (Claude Code, Codex, Google Antigravity,
  LangChain, LangGraph, …) with functionality preserved and two-way update safety — in
  `PROTOCOL.md` §16a (+ §6 selection, §10 mandatory compat/interop/regression testing),
  `docs/AGENT_ONBOARDING.md`, `README.md` (principle #9) and `CLAUDE.md`. Every future
  change is evaluated against it. Researched and queued for implementation as **IMP-011**
  (BACKLOG), grounded in authoritative 2026 sources (AGENTS.md / Agentic AI Foundation,
  Google Antigravity docs, LangGraph `langgraph.json`, A2A @ Linux Foundation + MCP).
- **IMP-010 — per-tool argument screening (ASI02; capability track).** Activated the
  `tools.per_tool_arg_validation` flag every profile declared but nothing read:
  `tools_check` gates *which* tool runs, and now `guardrails/checks/tool_args_check.py`
  (appended to `DEFAULT_CHECKS`) gates *what is passed to it* — in code, at the gate,
  before the tool runs. Structural/generic screening (tenant content patterns stay in
  config): control/NUL bytes in any string arg, path traversal / absolute / home / UNC
  paths on path-typed args (workspace-escape attempts), and oversized args are denied
  (fail-closed, audited). Abstains when the flag is off, on non-tool-calls, and on clean
  args. 7 new offline tests; full suite 303 passed / 2 skipped; demo green (relative
  paths pass). `docs/SECURITY.md` ASI02 row updated.
- **IMP-009 — network egress enforcement (LLM02 — exfiltration & SSRF; capability
  track).** Closed the exfiltration leg of the "lethal trifecta": the
  `execution.network_egress` policy every profile already declared (and all three
  shipped profiles configured) was enforced **only** in the onboarding sandbox, never
  in the running fortress. New `guardrails/checks/network_check.py` enforces it in
  code at the guardrail gate — `deny` (default) blocks all outbound, `allowlist`
  permits only `allow_domains` (exact/subdomain), `scope-only` permits only hosts in
  the human-authorized engagement scope. Destinations are extracted generically from
  tool-call args (by URL scheme or destination-key) and from scheme-URLs in sandbox
  commands, so it works for any imported agent's tools; fail-closed on an
  unparseable destination or unknown mode, abstains on non-networked actions. The
  authorized scope is threaded from `ScopeStore` via `SessionGuard`. Grounded in the
  OWASP Agentic Top 10 (2026) egress-boundary guidance; documented residual — a
  destination allowlist does not inspect content, so it layers with the Output Guard
  and the sandbox proxy. 7 new offline tests; suite unaffected (demo/tests use no
  networked tools). `docs/SECURITY.md` LLM02 row updated.
- **IMP-008 — session resource budgets (LLM10, capability track).** Closed the one
  unenforced control the config already promised: `max_cost_usd_per_session` (+ new
  opt-in token/wall-clock caps) are now enforced — at the guardrail gate (audited
  deny via `resources_check`) and as a pre-model-call loop stop
  (`SessionGuard.budget_status` → `stopped_reason="resource_budget"`), so a runaway
  agent is actually halted. Offline suite unaffected (offline cost = 0).
- **IMP-007 — optional OpenTelemetry export (LLM10).** `harness/observability/otel.py`
  ships a session's trace (+ a metrics summary as root-span attributes) to an OTLP/HTTP
  collector. **Off by default, zero cost when off, no core dependency** — enable via
  `observability.otel` and `pip install agentfortress[otel]`. Lazily imported; missing
  packages/endpoint degrade to a no-op. Wired through `SessionObserver.flush()` + the API.
- **IMP-005 — Docker sandbox conformance validator (verify-first).** The
  Docker-gated `DockerSandboxValidator` (sealed read-only source, `cap_drop=ALL`,
  no-new-privileges, no Docker socket, resource limits, `EgressLogProxy` logs+denies)
  was found already implemented and wired — so this closed the real gaps: corrected
  stale `docs/AGENT_ONBOARDING.md` (it was listed "unsupported"), and added the first
  **live** integration test (skip-guarded on Docker) exercising the in-container run
  + egress control. Live run validated end-to-end (6.75s); suite stays offline.
- **IMP-006 — tamper-evident audit ledger (ASI10).** Every ledger record is now
  hash-chained (`prev` + SHA-256 `hash`), so any post-hoc edit, reorder, or
  mid-history deletion is detectable. New `AuditLedger.verify()` / `verify_records()`
  and `agentfortress audit --verify` (exit 0 intact / 1 tampered). Append-only and
  fully offline; the module stays a dependency leaf. (Tail-truncation needs an
  external anchor — noted as future work.)
- **IMP-004 — secret scanning in CI.** New `secret-scan` job runs **gitleaks
  v8.30.1** over the full git history on every push/PR, fail-closed and redacted.
  Uses the MIT-licensed binary (version-pinned + SHA-256-verified), not the
  commercial `gitleaks-action`. Policy/allowlist in `.gitleaks.toml` (narrow,
  path+regex scoped). `CONTRIBUTING.md` documents local scanning + a pre-commit
  hook. Validated locally: `main` clean; a planted secret is caught.
- **IMP-003 — supply-chain hardening (ASI04).** `requirements.lock` — universal,
  exact-pinned, hash-verified (53 pkgs, 1159 hashes). CI installs with
  `--require-hashes` and a new `supply-chain` job runs `pip-audit` (no known vulns).
  Dockerfile builds from the lock. `requirements.txt` kept as the spec.
  Validated via a real CPython 3.11.18 clean install (uv).
- **IMP-001 — CI pipeline & Dependabot.** GitHub Actions workflow
  (`.github/workflows/ci.yml`) enforcing `ruff`, `black --check`, and the offline
  `pytest` suite on push/PR to `main` (py3.11 & py3.12). Security-hardened:
  SHA-pinned actions, least-privilege `contents: read` token, concurrency cancel.
  Added `.github/dependabot.yml` (github-actions + pip). Validated green:
  run 52059285018. (`57e6a81`)
- **IMP-002 — governance.** `SECURITY.md` (responsible disclosure via GitHub
  private vulnerability reporting, enabled on the repo), `CONTRIBUTING.md` (setup,
  CI gates, architecture rules), and **`LICENSE` — Business Source License 1.1**
  (anti-competition Additional Use Grant; Change Date 2030-12-27 → Apache-2.0).
  `pyproject.toml` + `README.md` updated to reference it.
- Autonomous Continuous & Recursive Improvement Protocol and its persistent state
  (`docs/improvement/`: `PROTOCOL.md`, `BACKLOG.md`, `STATE.md`, `CHANGELOG.md`).
- LinkedIn article series with infographics (`docs/articles/`: governance intro,
  guardrail engine, prompt firewall).

### Fixed
- **FIX-002:** removed an unused variable (`rows`) in `docs/assets/landing/_generate.py`
  that failed `ruff` (F841) and reddened CI on the landing-page commit (`f30f75b`).
  Fixed in the IMP-010 commit; surfaced the value of `ruff check .` covering `docs/`.
- **FIX-001:** declare `python-multipart` (>=0.0.18) — a real runtime dependency of
  the FastAPI upload endpoint that was undeclared, causing non-deterministic CI
  failures (caught by IMP-001). (`e1f9368`)
- Black formatting of `harness/loop/react.py` (pre-existing; left `main` red under
  `black --check`). No logic change. (`8a5f27a`)
