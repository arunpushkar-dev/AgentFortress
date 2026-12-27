# Contributing to AgentFortress

Thanks for your interest. AgentFortress is a generic, self-hosted agentic harness
("the fortress") in which portable specialist agents run under code-enforced
guardrails. Please read this before opening a PR — a few architectural rules are
non-negotiable and are enforced by tests.

## Setup

Python 3.11+.

```bash
pip install -r requirements.txt
pip install -e .          # editable install exposes the `agentfortress` CLI
```

## Dependencies (hash-locked)

`requirements.txt` is the human-readable spec; **`requirements.lock`** is the
resolved, exact-pinned, hash-verified artifact that CI and Docker install from
(`pip install --require-hashes -r requirements.lock`). To change a dependency:

```bash
# 1. edit requirements.txt, then regenerate the lock (universal, targets the 3.11 floor):
uv pip compile --universal --python-version 3.11 --generate-hashes -o requirements.lock requirements.txt
# 2. audit it, then commit both files:
python -m pip_audit -r requirements.lock
```

(Install `uv` with `pip install uv`; the CI/Docker *install* path uses plain pip.)

## Quality gates (run before every PR)

These are exactly what CI enforces (`.github/workflows/ci.yml`) on push/PR to
`main`, across Python 3.11 and 3.12:

```bash
python -m pytest -q          # full suite — offline, no network/keys/Docker
python -m ruff check .       # lint (authoritative)
python -m black --check .    # format (line length 100); run `python -m black .` to fix
```

A PR must be green on all three. Run a single file or test with
`python -m pytest tests/test_guardrails.py -q` or `… ::test_name -q`.

**Optional live tests.** A few integration tests exercise the Docker sandbox and
are **off by default** (CI and the normal suite stay offline). Opt in locally with
a running Docker daemon that supports host-gateway networking (Docker Desktop):

```bash
AGENTFORTRESS_LIVE_SANDBOX_TESTS=1 python -m pytest tests/test_onboarding.py -q
```

## Secret scanning

CI runs [gitleaks](https://github.com/gitleaks/gitleaks) over the **full git
history** on every push/PR (`secret-scan` job); any finding fails the build.
Policy and (deliberately narrow) allowlist live in [`.gitleaks.toml`](.gitleaks.toml).
Scan locally before pushing — either with the pinned Docker image:

```bash
docker run --rm -v "$(pwd):/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 \
  detect --source=/repo --config=/repo/.gitleaks.toml --redact
```

…or wire it as an optional local pre-commit hook (scans staged changes, blocks
the commit on a finding):

```bash
cat > .git/hooks/pre-commit <<'EOF'
#!/bin/sh
docker run --rm -v "$(pwd):/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 \
  protect --staged --source=/repo --config=/repo/.gitleaks.toml --redact || {
    echo "gitleaks: staged changes contain a secret — commit blocked."; exit 1; }
EOF
chmod +x .git/hooks/pre-commit
```

If gitleaks flags a genuine false positive (e.g. a new synthetic test fixture),
add a **narrow** allowlist entry to `.gitleaks.toml` — scope it with both `paths`
and `regexes` under `condition = "AND"` so it can never hide a real credential.

## Non-negotiable architecture rules

1. **Keep the fortress generic.** `harness/` must never contain tenant/domain
   logic. Pentest-specific (or any tenant) logic belongs in `ftes/`.
2. **Agents are portable.** An FTE is one self-contained folder (`agent.yaml` +
   `system_prompt.md` + optional `tools/`, `knowledge/`). Adding one must require
   **zero** changes to `harness/`. Copy `ftes/_template/` to start; roles must be
   unique across the registry.
3. **Least agency.** An FTE's `tools.allow` must be a subset of its guardrail
   profile's `tools.allow` (tested in `tests/test_pentest_crew.py`).
4. **Security is enforced in code, not prompts.** Deny-list beats allow-list;
   fail closed on any ambiguity or error; every decision is audit-logged. Do not
   weaken a control to simplify an implementation.
5. **Everything stays offline-testable.** Tests, `agentfortress demo`, and all
   CI paths use `ScriptedLLMClient` (deterministic fake model) and
   `LocalSandboxRunner` (subprocess, not Docker). Never require a live backend,
   network, keys, or Docker in a test.

## Adding enforcement or an agent

- **A new guardrail check:** add a module under `harness/guardrails/checks/` that
  abstains (returns `None`) on action kinds it doesn't own, then append it to
  `DEFAULT_CHECKS` in `harness/guardrails/engine.py`. Nothing else changes.
- **A prompt/output control:** add a check under `harness/guardrails/prompt/`
  (or `.../output/`) and register it in the relevant `ALL_CHECKS` / `STEPS`.
- **An FTE:** copy `ftes/_template/`; validate with `agentfortress fte validate`.

See `CLAUDE.md` and `docs/` (`SECURITY.md`, `PROMPT_GUARDRAILS.md`,
`OUTPUT_GUARDRAILS.md`, `AGENT_ONBOARDING.md`) for the full architecture.

## Commits & PRs

- Make focused commits with clear messages; keep unrelated changes separate.
- Update docs when behaviour, config, or architecture changes (don't document
  proposed features as done).
- The repo normalizes line endings to LF via `.gitattributes` (ignore CRLF
  warnings on Windows).
- After the server-side Python changes, restart uvicorn (started without
  `--reload`) to avoid running stale code.
- Never commit secrets (`.env`, `credentials.json`, `token.json` are gitignored).

## Reporting security issues

Do **not** open a public issue for vulnerabilities — see [`SECURITY.md`](SECURITY.md).
