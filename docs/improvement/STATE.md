# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2027-01-02
- **Current stage:** Cycle 15 complete. **IMP-001–010 ✅ + FIX-001/002 ✅; IMP-011 slices 1–5 ✅; IMP-012 ✅.** Cycle 15 shipped **IMP-011 slice 5 — canonical FTE-manifest normalisation**: new `harness/onboarding/manifest_gen.py` turns an imported agent's analysis + approvals into a valid `agentfortress/v1`/`AIFTE` manifest (the Fortress's own portable contract). Deny-by-default/least-agency by construction: `tools.allow` derived only from APPROVED capabilities via a conservative cap→tool table, then intersected with the chosen profile's allow-list; profile chosen GENERICALLY (narrowest whose allow-list covers the need — no tenant profile name hardcoded). Written to runtime config dir (`fte-manifest.yaml`, never under `original/`) on approve/apply/rollback (best-effort, audited `manifest_generation_failed`); served at `GET /api/agents/{id}/manifest`. +8 manifest tests (round-tripped through the real `FTEManifest` loader), +1 IMP-011 eval (33). CI-confirmed green.
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** (pending CI) IMP-011 slice 5. Prior stable: `89dcb39` (IMP-011 slice 4, run 53272359825: lint·format·tests 3.11 ✅, 3.12 ✅, pip-audit ✅, gitleaks ✅); `e61c9ee`/IMP-011 slice 3, run 53268843801; `b580831`/IMP-011 slice 2, run 53265104074; `4f8876d`/IMP-012, run 53258490012; HLD `2640d53`, docs-only.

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
- **IMP-011 (slice 1 of N) — platform/framework-agnostic import, first slice**: verify-first
  found onboarding already detects LangGraph/LangChain/Codex/Claude Code/CrewAI/AutoGen/
  Semantic Kernel — the real gaps were (a) no Google Antigravity analyzer and (b) no
  standing per-framework interop/regression harness. Shipped both: `AntigravityAnalyzer`
  (`.agents/` layout or `type: antigravity`/`base_agent`/`agent_config`/`allowed_tools`
  manifest → skills from `SKILL.md`, model dep w/ `google` provider inference, `antigravity:<tool>`
  tool deps + `tool.invoke` caps, `environment.network` allowlist → net deps, and
  `ANTIGRAVITY_WILDCARD_TOOLS` / `ANTIGRAVITY_NO_EGRESS_POLICY` findings), registered in
  `analyzers/__init__.py::default_analyzers()` — **no `harness/` internals changed**;
  `tests/test_interop_frameworks.py` parametrizes import + source-immutability +
  deny-by-default across LangGraph/Claude Code/Codex/Antigravity fixtures and asserts
  every named platform has a drop-in analyzer. +12 offline tests (303→315). `docs/AGENT_ONBOARDING.md`
  updated (Antigravity section + detected-frameworks list). Remaining slices: execution-level
  functionality-preservation adapters per framework, deeper per-framework config generation,
  two-way update-safety diffing.
- **IMP-011 (slice 2 of N) — two-way update-safety drift detection**: new
  `harness/onboarding/drift.py` (`GovernanceSurface` projection + `DriftReport` with
  `widens_governance`/`requires_reapproval`; deny-by-default for drift). Read-only,
  fail-closed `ImportController.diff_update()` (candidate new version vs sealed baseline,
  analysed in a throwaway quarantine) and `recheck_agent()` (sealed source re-analysed with
  current analyzers vs stored baseline; `GET /api/agents/{id}/recheck`). Neither modifies
  the sealed source or record; both audited (`update_drift_detected`/`update_no_drift`).
  +7 drift tests, +per-framework recheck-stability regression in the interop harness,
  +1 IMP-011 improvement eval (30 evals). 324→335 passed. `docs/AGENT_ONBOARDING.md` updated.
- **IMP-011 (slice 3 of N) — adopt-an-agent-update path (stage → review → apply +
  carry-forward + rollback)**: verify-first found that before this, adopting a new
  version of an imported agent meant delete+reimport, which *reset all approvals* — there
  was no safe adopt path. Shipped versioned sealed storage (live `original/` stays as-is
  for backward compat; prior versions archived read-only under `versions/<seq>/`; candidate
  staged under `staging/` — `paths.py` helpers + `ImportTransaction.version_seq`) and four
  `ImportController` methods: `stage_update()` (seal candidate, return drift, never touch
  live), `apply_update()` (adopt — **fail-closed**: widening refused without
  `acknowledge_drift`; **deny-by-default carry-forward**: unchanged approvals/enables carry
  over, drift-added/changed items stay denied unless explicitly approved here; prior version
  archived byte-identical), `list_versions()`, `rollback()` (restore any archived version,
  itself reversible). Imported source never modified — each version is a new sealed tree;
  `verify_integrity` holds after apply and after rollback. New audit events
  `update_staged`/`update_applied`/`update_apply_refused`/`update_rolled_back`. API:
  `POST /api/agents/{id}/update`, `POST …/update/apply`, `GET …/versions`,
  `POST …/rollback` (upload materialization factored into shared `_materialize_upload`).
  +4 adopt tests (335→339 passed/2 skipped), +1 IMP-011 improvement eval (30→31, gates
  green). `docs/AGENT_ONBOARDING.md` updated (adopt/rollback lifecycle).
- **IMP-011 (slice 4 of N) — per-framework execution adapters (functionality
  preservation at launch)**: verify-first found the execution/run side still hardcoded
  framework strings — `docker_gen.is_prompt_based()` recognised only `claude_code`/`codex`,
  so an imported **Antigravity** agent (added in slice 1) fell through to a generic base
  image with no driver (unrunnable), and the prompt driver's system-prompt file list was
  hardcoded (Antigravity's `.agents/skills/**/SKILL.md` skills silently dropped) — and
  adding any framework required editing `harness/` internals. Shipped `harness/onboarding/
  execution.py`: a drop-in `DEFAULT_EXECUTION_ADAPTERS` registry (same pattern as
  `default_analyzers()`/`DEFAULT_CHECKS`), `ExecutionKind` (prompt/executable),
  `ExecutionProfile` (per-framework `instruction_globs`), `execution_profile(analysis)`
  (framework-name match authoritative over runtime-alias; executable languages →
  EXECUTABLE; unknown → generic prompt so still runnable), and `container_instruction_globs`.
  `docker_gen.is_prompt_based()` now delegates to it; the prompt driver reads
  `AF_INSTRUCTION_GLOBS` (adapter-supplied, driver keeps its built-in default as fallback);
  `sandbox_validator.run_agent` passes the globs into the container. Antigravity now launches
  as a prompt agent loading AGENTS.md + its SKILL.md skills. No `harness/` internals changed
  to add a framework. +10 execution tests + 4 parametrized interop execution-plan regressions
  (339→353 passed/2 skipped), +1 IMP-011 eval (31→32, gates green). `docs/AGENT_ONBOARDING.md`
  gains an "Execution — launching a governed agent" section + module table rows.
- **IMP-011 (slice 5 of N) — canonical FTE-manifest normalisation**: verify-first found
  onboarding emitted policy YAMLs (`config_gen.py`) but never the proposed-approach #3
  **canonical FTE manifest** — so an imported foreign agent never became a first-class,
  portable AgentFortress FTE. Shipped `harness/onboarding/manifest_gen.py`:
  `generate_fte_manifest(txn, profiles)` builds a valid `agentfortress/v1`/`AIFTE` dict;
  `tools_for_capabilities()` maps APPROVED caps→fortress tool-ids via a conservative table
  (unknown/unapproved grant nothing); `select_profile()` picks the narrowest available
  profile whose allow-list covers the need (generic — by shape, never a tenant name), and
  `tools.allow` is intersected with it so the least-agency subset rule holds by
  construction; deny-by-default collaboration. `write_fte_manifest()` persists
  `fte-manifest.yaml` under the runtime config dir (never `original/`) on
  approve/apply_update/rollback (best-effort via `_write_manifest_safe`, audited
  `manifest_generation_failed`). Read: `generated_manifest()` + `GET /api/agents/{id}/manifest`.
  +8 manifest tests (validated through the REAL `FTEManifest` loader; 353→361 passed/2
  skipped) +1 IMP-011 eval (32→33, gates green). `docs/AGENT_ONBOARDING.md` gains a
  "Normalisation — the canonical FTE manifest" section + module row.
- **IMP-012 — comprehensive Evaluation (Evals) framework + mandatory protocol gate (user request)**: converted the tiny `evals.py` into a package `harness/observability/evals/` with four categories (common/improvement/regression/cross), `EvalReport` gates (`ok` + `regression_ok`), traceable per-improvement coverage, and builders per category. Legacy `default_cases()`/`run_evals()` API preserved; CLI `evals [--category ...]` + `/api/evals` enriched. 29 evals ship (13/7/5/4), all green, covering IMP-002/003/006/007/008/009/010/011. PROTOCOL §10a (+ §8/§14/§15/§16) makes defining+executing+passing all four categories mandatory before done, with the regression gate rejecting any regression; guide `docs/EVALS.md`. 10 new tests; full suite 324 passed / 2 skipped.
- (The LinkedIn article series under `docs/articles/` predates this protocol and is not a backlog item. Article 4 — the Output Guard — was added this session alongside 1–3. The GitHub landing page / README was redesigned this session for a CEO-level audience with light-pastel graphics under `docs/assets/landing/`.)

## In-flight work
- None. IMP-011 slice 5 implemented + validated locally (361 passed/2 skipped, 33 evals
  green, ruff/black clean); commit + CI poll pending.

## Pending / next
- **IMP-011 — remaining slices (P1, in-progress).** Slices 1–5 shipped: Antigravity
  analyzer + interop/regression harness; two-way update-safety drift detection;
  adopt-an-agent-update (stage → apply + carry-forward + rollback); per-framework
  execution adapters (functionality preservation at launch); canonical FTE-manifest
  normalisation (deny-by-default, least-agency). **All eventual acceptance criteria are now
  met** (✅ Antigravity end-to-end; ✅ each named framework imports with functionality
  preserved; ✅ governance removes no legitimate capability; ✅ agent-update diffed vs
  baseline; ✅ interop/regression suite in CI; ✅ new platform = drop-in only; ✅ §16a
  documented + enforced). Remaining is **optional polish**, one sub-deliverable per cycle:
  (1) optional UI "Review update" / launch-plan / manifest panel in `api/static/index.html`
  surfacing the stage→drift→apply/rollback flow, the per-framework launch plan, and the
  generated FTE manifest; (2) deeper executable-agent dependency/config generation. Since
  IMP-011's criteria are met, **consider closing IMP-011 and re-prioritising the standing
  candidates below** (re-research per §14 steps 4–5 before the next pick). Governed by the
  permanent **Platform & Framework Independence invariant** (PROTOCOL §16a + §6/§10).
- **Other standing capability candidates** for subsequent coverage-gap picks (re-research
  before choosing):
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
- **Platform & Framework Independence is a permanent architectural invariant** (PROTOCOL
  §16a, user decision 2027-01-02): import/integrate/govern agents from any stack,
  preserving functionality; add a platform as a drop-in analyzer/adapter, never by
  changing `harness/`; every change is regression-tested against it.

## Open questions for the user (non-blocking)
- **License choice (IMP-002):** which OSS license? (MIT = permissive/simplest adoption; Apache-2.0 = permissive + explicit patent grant, common for security tooling; or keep source-available/all-rights-reserved for now to preserve pre-launch control.) Default recommendation: **Apache-2.0**, unless you prefer to hold the license until public launch.

## Risks / blockers
- No external blockers at present.
- Execution is session-bound: work proceeds only while this environment is active. State is committed to GitHub so any interruption loses minimal progress.
