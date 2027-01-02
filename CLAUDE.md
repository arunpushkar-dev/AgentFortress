# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

AgentFortress is a generic, self-hosted agentic harness ("the fortress") in which portable specialist agents ("AI FTEs") run under code-enforced guardrails. The harness is tenant-agnostic; the first tenant is an authorized pentest crew. See `README.md` and `docs/SECURITY.md` for the full picture.

## Commands

```bash
pip install -r requirements.txt && pip install -e .   # setup (editable install exposes `agentfortress`)

python -m pytest -q                      # run the whole suite (offline, no network/keys)
python -m pytest tests/test_guardrails.py -q          # one file
python -m pytest tests/test_guardrails.py::test_denylist_beats_allowlist -q   # one test
python -m ruff check .                   # lint (ruff is authoritative; line length owned by black)
python -m black .                        # format (line-length 100)

python -m uvicorn api.main:app --host 127.0.0.1 --port 8000   # web UI + API at :8000
agentfortress demo example.com           # full offline recon->scan->enum->analyze->report engagement
agentfortress list | configure | evals | audit            # CLI surface (see harness/cli.py)
python docs/infographics/_generate.py    # regenerate docs/infographics/*.svg
```

The test suite, `agentfortress demo`, and all CI-relevant paths are **fully offline** — they use `ScriptedLLMClient` (deterministic fake model) and `LocalSandboxRunner` (subprocess, not Docker). Keep new tests offline the same way; never require a live backend or Docker in a test.

**Evals are the acceptance gate.** The offline evaluation framework in `harness/observability/evals/` (four categories — common / improvement-specific / regression / cross-improvement; guide `docs/EVALS.md`) must pass for any change, and the **regression gate** (`EvalReport.regression_ok` — no common/regression eval may fail) rejects anything that weakens an established guarantee. Every improvement adds its own eval; run `agentfortress evals` (or `python -m pytest tests/test_evals_framework.py`). This is mandated by `docs/improvement/PROTOCOL.md` §10a.

## Architecture: the one thing to understand first

Two worlds, kept strictly apart:

- **`harness/`** is the generic fortress — it never contains tenant/domain logic. If you're about to put pentest-specific (or any tenant) logic in `harness/`, stop: it belongs in `ftes/`.
- **`ftes/<name>/`** are portable agent folders (`agent.yaml` + `system_prompt.md` + optional `tools/`, `knowledge/`). An FTE is self-contained — zipping a folder and dropping it into another fortress must work. Adding one requires **zero** changes to `harness/`.

`settings/` is the operator-editable control plane (YAML → validated Pydantic in `harness/config.py`): `harness.yaml` (backends, loop budgets), `guardrails/*.yaml` (profiles), `interaction_matrix.yaml` (who may delegate to whom).

### The guardrail engine is the center of gravity

`harness/guardrails/engine.py` evaluates every attempted **Action** (tool_call, sandbox_command, memory_write, delegation, input — see `types.py`) against an FTE's **GuardrailProfile** (`profiles.py`, loaded from `settings/guardrails/`) and returns a **Decision** (allow / deny / needs_approval). Laws, enforced here and relied on everywhere:
- **Deny-list beats allow-list; fail-closed** — any check error, or no check vouching, denies.
- **Every decision is audit-logged** to the append-only ledger (`harness/observability/audit.py`).
- Checks live in `harness/guardrails/checks/` — **one module per OWASP control family**, each abstaining (returns `None`) on action kinds it doesn't own. To add enforcement: write a check that abstains on non-matching kinds, then append it to `DEFAULT_CHECKS` in `engine.py`. Nothing else changes.

### The Prompt Firewall (`harness/guardrails/prompt/`)

A Fortress-owned subsystem layered on the guardrail engine (same `allow/deny/
needs_approval`, fail-closed, audited). The FTE **declares** prompt config
(optional `prompt:` block on the manifest, defined in `harness/fte/prompt_config.py`
— role, template, protected_instructions, requested context, rewrite ops); the
Fortress **enforces** via `settings/guardrails/prompt.yaml` → `Settings.prompt_security`.
Two enforcement points, so every model call is governed: `build_agent` runs the
**build phase** (`PromptFirewall.build_system_prompt` — template validation,
context-boundary, role binding, instruction locking; raises `PromptFirewallError`
fail-closed) and `ReActAgent.run_iter` runs the **turn phase**
(`inspect_turn` before each `llm.chat`). Precedence is tighten-only: Fortress →
profile (`GuardrailProfile.prompt`) → FTE → session; a profile that weakens a
mandatory control is rejected at load. Trust is assigned from a component's
**source**, never its content (`prompt/models.py`). Add a new control as a
`prompt/<name>.py` check + entry in `firewall.ALL_CHECKS`. The package `__init__`
is deliberately light (no `firewall` import) so `config` can load the policy
without a cycle — import the firewall from its submodule. Full docs:
`docs/PROMPT_GUARDRAILS.md`.

### The Output Guard (`harness/guardrails/output/`)

The release-side mirror of the Prompt Firewall: *agent creates content, the
Fortress governs release*. Same shape (`allow/deny/needs_approval`, fail-closed,
audited), layered on its own policy. The FTE **declares** an additive
`output_contract` (format/schema/required-forbidden fields/citations/categories —
`harness/fte/output_contract.py`; there is deliberately **no** field to disable a
control); the Fortress **enforces** via `settings/guardrails/output.yaml` →
`Settings.output_security`. Enforcement point: `ReActAgent._finalize` routes every
**FINAL** (and the budget-exhausted stop) through `OutputGuard.review` before it
leaves the loop — `build_agent` constructs the guard, so Manager, specialists, and
A2A-delegated agents (released on the `a2a` channel) are all governed. The engine
(`output/engine.py`) runs an ordered pipeline (`STEPS`) on a shared
`PipelineContext`, applies sanitize/mask/redact transforms in place, then
**re-validates** so a transform cannot reintroduce secrets/PII; `CRITICAL` controls
fail closed. Precedence is tighten-only: Fortress → profile
(`GuardrailProfile.output_guardrails.controls`, validated at load) → FTE contract →
runtime; per-channel operator overrides apply last. Tenant-specific policy
(policy-filter / restricted-topic patterns) lives in config, never in `harness/`.
Add a control as an `output/<name>.py` check + a `*Ctrl` on `OutputSecurityPolicy`
+ an entry in `engine.STEPS`. The package `__init__` is light (engine imported via
submodule) so `config` can load the policy without a cycle. Full docs:
`docs/OUTPUT_GUARDRAILS.md`.

### The Agent Auto-Onboarding engine (`harness/onboarding/`)

Import ANY agent (folder/zip/local path) built in any language/framework and
govern it from the outside — **the imported source is never modified** (that is the
product guarantee; see `docs/AGENT_ONBOARDING.md`). **Platform & Framework
Independence is a permanent architectural invariant** (PROTOCOL §16a): AgentFortress
must import/integrate/govern agents from any stack (Claude Code, Codex, Google
Antigravity, LangChain, LangGraph, …) preserving their functionality, and every change
is evaluated against it — add a new platform as a drop-in analyzer/adapter
(`analyzers/__init__.py::default_analyzers()`), never by changing `harness/` internals. Generic fortress machinery, so
it lives in `harness/`, reuses the `AuditLedger` and the `.harness/` + env-override
state convention, and is surfaced by `api/main.py` (`/api/agents/*`) + the **Import
Agent** wizard in `api/static/index.html`. The immutability guarantee is physical,
not by convention: `integrity.py` seals a SHA-256-hashed read-only copy under
`imports_root/<tenant>/<agent>/original/`; everything generated lands under a
*separate* `runtime_root` (`paths.py`); nothing is ever written under `original/`.
Two authorization invariants are structural and enforced in tests: **detection ≠
authorization** (every `Capability` starts `DETECTED`; all denied by default) and
**presence ≠ enablement** (every `Skill` starts `DISCOVERED`; enabling changes state
only, never skill bytes). The pipeline (`controller.ImportController`) is static —
**imported code is never executed** during analysis: quarantine → integrity →
inventory → plugin analyzers (`analyzer.AgentAnalyzer`; add one to
`analyzers/__init__.py::default_analyzers()`, nothing else changes) → capability
graph → deterministic `risk.py` → external `config_gen.py` (deny-by-default) →
conformance (`conformance.py`; live sandbox execution is a pluggable hook, the
offline default does static conformance only). Path roots are env-overridable
(`AGENTFORTRESS_IMPORTS_DIR`, `AGENTFORTRESS_AGENT_RUNTIME_DIR`) for test isolation;
tenant isolation is path-structural + id validation (`paths.validate_id`).

### `harness/runtime.py` is the assembly point (and the cycle boundary)

`build_agent()` is the **only** place that wires an FTE into a runnable: profile → `SessionGuard` → `ReActAgent` with the guard as its tool gate, tools registry, context builder, observation sanitizer, memory, sandbox, broker, and observer. `build_broker()` wires the A2A broker with a per-role agent factory. Nothing under `harness/` imports `runtime.py` — that's deliberate, so `runtime` can import everything without cycles. Keep it that way. Related cycle-avoidance already in place: `observability/audit.py` computes its own repo root (doesn't import `config`); `config.py` lazy-imports `guardrails.profiles`; `fte/registry.py` lazy-imports `fte/manager.py`.

### The loop and A2A

`harness/loop/react.py` is a **provider-agnostic ReAct loop** using a plain-text `ACTION: {...}` / `FINAL: ...` protocol (not a vendor's function-calling), so the same loop drives OpenAI/Kimi/Ollama and is trivially testable. Every tool call passes through a `gate` (the `SessionGuard`) before running — a denied tool never executes. Untrusted tool output is run through `context/sanitize.py` before entering context. `run_iter()` streams events for the SSE endpoint; `run()` is built on it.

`harness/a2a/broker.py` is the gatehouse: delegation is checked against the **caller's** profile + the `interaction_matrix` (default-deny), the callee's `callable_by_peers`, and a delegation-depth cap; messages are HMAC-signed and audited.

### The Manager (built-in orchestrator)

`harness/fte/manager.py` defines a Manager FTE that `FTERegistry.discover()` **always** includes and places first (synthesized from an embedded default if `ftes/manager/` is absent). It's the default agent the user talks to; its context is built with a live **team roster** (every FTE's role + purpose), so a newly added agent is known automatically. It activates peers via `delegate`, enabled by the `Manager: ["*"]` wildcard in `interaction_matrix.yaml` (`may_call` treats `"*"` as any callee; the callee's `callable_by_peers` and the depth cap still apply).

## API, UI, and the runtime-restart gotcha

`api/main.py` (FastAPI) exposes the fortress; **sessions run through `runtime.build_agent`, so the same guardrail engine enforces server-side** — never trust the client. Two UIs: `api/static/index.html` is a zero-build dashboard served at `/` (this is what actually runs here), and `web/` is the React+Vite SPA source (canonical, but needs a Node build — not built in this environment).

**Gotcha:** uvicorn is started without `--reload`. After editing any **Python**, restart the server (kill the process on :8000, relaunch) — otherwise it runs stale code. Static HTML/JS (`api/static/`) is served fresh per request and needs no restart.

## Runtime state and test isolation

All mutable runtime state lives under `.harness/` (gitignored), never in the portable FTE folders: `audit/ledger.jsonl`, `fte_state/` (per-FTE persisted backend choice), `fte_icons.json` (agent→icon assignments), `scopes.json` (human scope authorizations), `engagements/` (per-run workspaces + findings). These are overridable for test isolation via env vars (`AGENTFORTRESS_STATE_DIR`, `AGENTFORTRESS_AUDIT_LEDGER`, `AGENTFORTRESS_SCOPES`) or by monkeypatching the module constant (`api.main.FTE_ICONS_FILE`).

Agent icons (`icons/`) are assigned a default **once and persisted** (`assign_icons` in `api/main.py`); an existing assignment (user choice or prior default) is never changed by adding files to `icons/` — only the user's `set_icon` changes it.

## Conventions

- Python 3.11+, typed, heavily commented (teaching codebase). Pydantic models with `extra="forbid"` for config; invalid config fails loudly via `ConfigError`.
- Adding an FTE: copy `ftes/_template/`; roles must be unique across the registry; an FTE's `tools.allow` must be a subset of its guardrail profile's `tools.allow` (least agency — tested in `tests/test_pentest_crew.py`).
- This runs on Windows under Git Bash; `.gitattributes` normalizes to LF (ignore the CRLF warnings on commit).
- End commit messages with: `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`
