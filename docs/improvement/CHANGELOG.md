# Changelog

All notable improvements to AgentFortress are recorded here, per
[`PROTOCOL.md`](PROTOCOL.md) §13. Format follows [Keep a Changelog](https://keepachangelog.com/);
this project is pre-1.0 and versioning is not yet tagged.

## [Unreleased]

### Added
- **IMP-001 — CI pipeline & Dependabot.** GitHub Actions workflow
  (`.github/workflows/ci.yml`) enforcing `ruff`, `black --check`, and the offline
  `pytest` suite on push/PR to `main` (py3.11 & py3.12). Security-hardened:
  SHA-pinned actions, least-privilege `contents: read` token, concurrency cancel.
  Added `.github/dependabot.yml` (github-actions + pip). Validated green:
  run 52059285018. (`57e6a81`)
- **IMP-002 (partial) — governance docs.** `SECURITY.md` (responsible disclosure
  via GitHub private vulnerability reporting, now enabled on the repo) and
  `CONTRIBUTING.md` (setup, CI gates, architecture rules). `LICENSE` pending the
  maintainer's choice.
- Autonomous Continuous & Recursive Improvement Protocol and its persistent state
  (`docs/improvement/`: `PROTOCOL.md`, `BACKLOG.md`, `STATE.md`, `CHANGELOG.md`).
- LinkedIn article series with infographics (`docs/articles/`: governance intro,
  guardrail engine, prompt firewall).

### Fixed
- Black formatting of `harness/loop/react.py` (pre-existing; left `main` red under
  `black --check`). No logic change. (`8a5f27a`)
