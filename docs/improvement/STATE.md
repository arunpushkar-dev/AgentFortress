# AgentFortress — Improvement Continuity State

Persistent checkpoint per [`PROTOCOL.md`](PROTOCOL.md) §11. Always update + commit
this before stopping, approaching context limits, or any interruption. On the next
`Improve`, resume from **Next planned activity** below.

---

- **Last updated:** 2026-12-27
- **Current stage:** Cycle 1 complete. IMP-001 ✅, IMP-002 ✅ (incl. BSL LICENSE), FIX-001 ✅. Clean, fully-green checkpoint.
- **Repo / source of truth:** https://github.com/arunpushkar-dev/AgentFortress (public, `main`)
- **Last stable checkpoint (commit):** set by the LICENSE/IMP-002-close commit below (CI validated green beforehand on `e1f9368`).

## Completed improvements
- **IMP-001 — CI pipeline & Dependabot** (`57e6a81`, prereq `8a5f27a`). Validated green: run 52059285018.
- **FIX-001 — declare `python-multipart`** (`e1f9368`). CI-caught undeclared runtime dep. Validated green: run 52061507949.
- **IMP-002 — governance**: `SECURITY.md` + `CONTRIBUTING.md` (`13a63a4`) + **BSL 1.1 `LICENSE`** (anti-competition grant, → Apache-2.0 on 2030-12-27) + pyproject/README (this commit). GitHub private vulnerability reporting enabled.
- (The LinkedIn article series under `docs/articles/` predates this protocol and is not a backlog item.)

## In-flight work
- None. Cycle 1 closed cleanly.

## Pending / next
- **Next `Improve` (cycle 2) will start with:** **IMP-003 (supply-chain hash-lock)** —
  P1, unblocked. Higher-risk (can break installs; needs network for
  `pip-compile --generate-hashes` and a clean-install validation), so it gets its
  own careful cycle. Approach: generate `requirements.lock` with hashes, wire
  `pip-audit` into CI, validate a clean install, keep the offline suite green.
- **Then:** IMP-004 (gitleaks secret scanning in CI — low-risk, additive) → IMP-006
  (verify/strengthen audit-ledger tamper-evidence) → IMP-005 (Docker sandbox
  validator) → IMP-007 (OTel).
- **Blocked:** **IMP-002 LICENSE** — awaiting the user's license choice (Apache-2.0
  recommended). The one genuine external dependency; everything else is actionable.

## Key decisions / notes
- The offline guarantee is a hard constraint (CLAUDE.md): tests, `demo`, and CI-relevant paths must stay offline (ScriptedLLMClient + LocalSandboxRunner); never require live backends or Docker in a test.
- Tenant/domain logic must never enter `harness/` — it belongs in `ftes/`.
- Precedence everywhere is tighten-only; fail-closed; deny-beats-allow.

## Open questions for the user (non-blocking)
- **License choice (IMP-002):** which OSS license? (MIT = permissive/simplest adoption; Apache-2.0 = permissive + explicit patent grant, common for security tooling; or keep source-available/all-rights-reserved for now to preserve pre-launch control.) Default recommendation: **Apache-2.0**, unless you prefer to hold the license until public launch.

## Risks / blockers
- No external blockers at present.
- Execution is session-bound: work proceeds only while this environment is active. State is committed to GitHub so any interruption loses minimal progress.
