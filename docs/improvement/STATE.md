# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2026-12-27
- **Current stage:** Cycle 1 in progress. IMP-001 (CI) complete & validated. Proceeding to IMP-002 (governance docs).
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** `57e6a81` (CI + Dependabot; CI green).

## Completed improvements
- **IMP-001 — CI pipeline & Dependabot** (`57e6a81`, prereq `8a5f27a`). Validated green: run 52059285018 (py3.11 + 3.12). See BACKLOG.
- (The LinkedIn article series under `docs/articles/` predates this protocol and is not a backlog item.)

## In-flight work
- **IMP-002 (partial)** — adding `SECURITY.md` + `CONTRIBUTING.md` (unblocked). The `LICENSE` sub-item is **blocked on the user's license choice** (see Open questions).

## Pending / next
- **Immediate (this cycle):** finish IMP-002 unblocked part — `SECURITY.md` (GitHub private vulnerability reporting) + `CONTRIBUTING.md`.
- **Next item (cycle 2 or when unblocked):** **IMP-003 (supply-chain hash-lock)** — P1, unblocked but higher-risk (can break installs; needs a clean-install validation and network for `pip-compile --generate-hashes`), so it gets its own careful cycle rather than being rushed after IMP-002.
- **Blocked:** **IMP-002 LICENSE** — awaiting the user's license choice (Apache-2.0 recommended). This is the one genuine external dependency; everything else is actionable.

## Key decisions / notes
- The offline guarantee is a hard constraint (CLAUDE.md): tests, `demo`, and CI-relevant paths must stay offline (ScriptedLLMClient + LocalSandboxRunner); never require live backends or Docker in a test.
- Tenant/domain logic must never enter `harness/` — it belongs in `ftes/`.
- Precedence everywhere is tighten-only; fail-closed; deny-beats-allow.

## Open questions for the user (non-blocking)
- **License choice (IMP-002):** which OSS license? (MIT = permissive/simplest adoption; Apache-2.0 = permissive + explicit patent grant, common for security tooling; or keep source-available/all-rights-reserved for now to preserve pre-launch control.) Default recommendation: **Apache-2.0**, unless you prefer to hold the license until public launch.

## Risks / blockers
- No external blockers at present.
- Execution is session-bound: work proceeds only while this environment is active. State is committed to GitHub so any interruption loses minimal progress.
