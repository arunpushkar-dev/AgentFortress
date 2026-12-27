# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2026-12-27
- **Current stage:** Protocol installed; provisional backlog seeded from repo inspection. **No improvement cycle has run yet.**
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** to be set by the commit that adds these files.

## Completed improvements
- None yet. (The LinkedIn article series under `docs/articles/` predates this protocol and is not an improvement-backlog item.)

## In-flight work
- None.

## Pending / next
- **Next planned activity (on `Improve`):** Execute PROTOCOL §14 steps 1–8:
  1. Recover state (this file + `BACKLOG.md`).
  2. Present status.
  3. (No pending implementation to finish.)
  4. Research-validate the P1 items (IMP-001 CI, IMP-002 governance, IMP-003 supply-chain) against current best practice; reprioritize.
  5. Implement the highest-priority eligible item — current provisional pick: **IMP-001 (CI pipeline)**, as it has no external dependencies and immediately enforces existing quality gates (lowest risk, enables IMP-003/IMP-004).
  6–7. Verify, document, commit & push.
  8. Continue to the next item.

## Key decisions / notes
- The offline guarantee is a hard constraint (CLAUDE.md): tests, `demo`, and CI-relevant paths must stay offline (ScriptedLLMClient + LocalSandboxRunner); never require live backends or Docker in a test.
- Tenant/domain logic must never enter `harness/` — it belongs in `ftes/`.
- Precedence everywhere is tighten-only; fail-closed; deny-beats-allow.

## Open questions for the user (non-blocking)
- **License choice (IMP-002):** which OSS license? (MIT = permissive/simplest adoption; Apache-2.0 = permissive + explicit patent grant, common for security tooling; or keep source-available/all-rights-reserved for now to preserve pre-launch control.) Default recommendation: **Apache-2.0**, unless you prefer to hold the license until public launch.

## Risks / blockers
- No external blockers at present.
- Execution is session-bound: work proceeds only while this environment is active. State is committed to GitHub so any interruption loses minimal progress.
