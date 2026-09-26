# AgentFortress — Roadmap

Built incrementally, **one Harness Component at a time**. Each phase ships with:
code + unit tests + one offline mocked-LLM end-to-end test + an infographic under
`docs/infographics/` + updated docs + a single commit. We pause for review after
each phase.

| Phase | Focus | Status |
|-------|-------|--------|
| **0** | **Scaffold** — repo layout, Pydantic settings loaders, backend catalog, Dockerfile + compose, CLI (`list`, `backends`, `chat`, `configure`) | ✅ done |
| **1** | **Component 1: Loop** — provider-agnostic LLM client; AI FTE manifest loader + registry; per-FTE backend wizard (persisted); bare stateful loop | ✅ done |
| **2** | **Component 2: Tools** — `@tool` registry + auto-schema; core tools; loop → ReAct with step budget; per-FTE tool grants | ✅ done |
| **3** | **Guardrail engine (foundation)** — profile schema + loader + `engine.evaluate(action, profile)`; tool-call checks; denied tool never runs and is audit-logged | ✅ done |
| **4** | **Component 3: Context** — context builder (prompt layers + history + tool results + intent); history strategy; input guardrails (injection filter, untrusted-instruction stripping) | ✅ done |
| **5** | **Component 4: Environment** — disposable Docker sandbox, scoped bind-mount, orphan cleanup; execution guardrails; **Scope Authorization Gate** | ✅ done |
| **6** | **Component 5: Memory** — short-term session + long-term findings store; RAG with source validation; web search; memory guardrails (ASI06) | ✅ done |
| **7** | **A2A collaboration** — Agent Card registry; `delegate` tool; interaction-matrix enforcement; signed messages; delegation-depth cap | ✅ done |
| **8** | **Component 6: Observability + Audit** — model/tool logs; traces; token/latency/cost metrics; append-only audit ledger; evals | ✅ done |
| **9** | **The pentest crew** — Recon, Scanner, Enumerator, Vuln Analyst, Reporter, Pentest Lead from the template; wire the matrix | ✅ done |
| **10** | **Enterprise UI** — FastAPI + React screens (dashboard, engagement view, guardrails, scope auth, findings, audit, import) | ✅ done |
| **11** | **Import experience & docs** — `fte validate/import` CLI; `docs/SECURITY.md` risk→control table; final end-to-end demo | ✅ done |

---

## Phase 0 — Scaffold (done)

**Delivered**

- Full repository layout (§4 of the brief).
- `harness/config.py`: Pydantic models + loaders for `harness.yaml`, guardrail
  profiles, and the interaction matrix, with fail-loud validation and
  cross-reference checks (`default_guardrail_profile` must exist, matrix shape,
  profile-name/filename agreement).
- Backend catalog for Ollama / OpenAI / Kimi; secrets resolved from the
  environment **by name only** — never stored in settings.
- CLI (`harness/cli.py`, Typer + Rich): `backends`, `list`, `configure`, `chat`
  (Phase-0 stub). `configure` doubles as a config *doctor*.
- The importable AI FTE template under `ftes/_template/` (agent.yaml, system
  prompt, icon, README).
- The three shipped guardrail profiles and the pentest interaction matrix.
- `Dockerfile` (control-plane) + `docker-compose.yml`; the control-plane image
  is deliberately separate from the sandbox image (arriving in Phase 5).
- Reusable infographic generator + `phase0_scaffold.svg`.

**Definition of Done:** 17 tests pass, ruff-clean, black-formatted, fully offline
(no network, no API keys).

**Assumptions flagged**

- `chat` and the full FTE *registry* are intentionally stubbed here; they are
  Phase 1 deliverables. Phase 0 `chat` only proves an FTE + backend resolve.
- Guardrail profiles load through a permissive Phase-0 stub model; the full,
  block-by-block enforced schema is Phase 3 (kept separate on purpose so the
  engine owns enforcement).

---

## Phase 1 — Component 1: Loop (done)

**Delivered**

- **Provider-agnostic LLM layer** (`harness/llm/`): an `LLMClient` protocol with a
  single `chat(messages)` method; `OpenAICompatibleClient` that serves OpenAI,
  Kimi/Moonshot and Ollama through one code path (base URL, key env, and
  `extra_body` all come from the backend catalog); a `ScriptedLLMClient` for
  deterministic offline runs that records every batch of messages it is sent.
  Live clients **fail closed** when a required API key is absent — no network hit.
- **AI FTE runtime** (`harness/fte/`): `manifest.py` (the full `agent.yaml`
  schema from brief §6.2, with an `apiVersion`/`kind` gate — ASI04); `registry.py`
  which discovers `ftes/*/agent.yaml`, validates each manifest's guardrail
  profile and suggested backend against the settings, and enforces unique roles;
  `state.py` which persists the per-FTE backend choice to
  `.harness/fte_state/<folder>.json` — deliberately **outside** the portable
  agent folder so it stays drop-in clean.
- **Bare stateful loop** (`harness/loop/`): builds the system message from the
  injected intent + `system_prompt.md` (+ static files), replays the full history
  every turn, and caps model calls with the fortress step budget (LLM10).
- **CLI**: `setup <fte>` (backend wizard, persisted; non-interactive with
  `--backend/--model`), a real interactive `chat <fte>` session, and a
  registry-backed `list` that shows each FTE's resolved backend.

**Definition of Done:** 37 tests pass (incl. the DoD test proving full history is
replayed across turns), ruff-clean, black-formatted, fully offline.

**Assumptions flagged**

- Context assembly is intentionally minimal here (intent + prompt + static
  files). The real context builder and pluggable history strategy are Phase 4.
- The loop is single-model-call-per-turn; tools and the ReAct think→act→observe
  cycle arrive in Phase 2, and the step budget will then govern reasoning steps.
- The interactive `chat` network path (talking to a live Ollama/OpenAI/Kimi) is
  not covered by automated tests, which stay offline; the loop itself is proven
  against `ScriptedLLMClient`.

---

## Phase 2 — Component 2: Tools (done)

**Delivered**

- `harness/tools/registry.py`: the `@tool` decorator that auto-generates a JSON
  schema from a function's signature, type hints and docstring; a `ToolRegistry`
  that validates arguments and executes tools, capturing any failure as a uniform
  `ToolResult` (tools can never crash the loop). A `ctx: ToolContext` parameter is
  injected by the harness and hidden from the model.
- `harness/tools/core.py`: `read`, `write`, `list` (confined to the FTE workspace;
  path-escape attempts refused — ASI05), a `bash` placeholder (real shell only in
  the Phase-5 sandbox), and `http_get` / `dns_lookup` (network, egress-gated from
  Phase 5).
- `harness/loop/react.py`: the loop rebuilt as **ReAct** (think→act→observe) using
  a provider-agnostic `ACTION:`/`FINAL:` text protocol. Bounded by the step budget.
- **Per-FTE tool grants** enforced by a gate that runs *before* each tool call: a
  denied tool never executes and the model is told why. Phase 2's gate is the
  manifest allow-list; Phase 3 replaces it with the guardrail engine.
- CLI `tools` command lists the registered core tools.

**Definition of Done:** 49 tests pass (incl. proof a denied tool never runs and a
budget-exhausted loop stops cleanly), ruff-clean, black-formatted, offline.

**Assumptions flagged**

- The action protocol is text-based (not a provider's native function-calling) to
  stay identical across OpenAI/Kimi/Ollama and be trivially testable offline.
- Tool-grant enforcement lives in the loop's gate for now; Phase 3 routes it
  through `engine.evaluate` so denials are also audit-logged.

---

## Phase 3 — Guardrail engine (foundation) (done)

**Delivered**

- `harness/guardrails/profiles.py`: the full, enforced profile schema (all 10
  blocks from brief §6.3) with safe defaults. The Phase-0 stub is gone;
  `config.load_settings()` now validates every shipped profile fully.
- `harness/guardrails/types.py`: `Action`, `Decision` (allow/deny/needs_approval
  with control + reason), and `EvalContext` (per-turn counters, FTE grants).
- `harness/guardrails/checks/`: one module per control family — `tools_check`
  (ASI02) and `resources_check` (LLM10) land now; the rest arrive with their
  phases.
- `harness/guardrails/engine.py`: `GuardrailEngine.evaluate(action, profile)`
  aggregating checks with **deny-list beats allow-list**, **fail-closed** (any
  check error or no vouch → deny), and audit logging of **every** decision.
  `SessionGuard.gate` plugs the engine into the ReAct loop.
- `harness/observability/audit.py`: the append-only JSONL **audit ledger**.
- `harness/runtime.py`: `build_agent()` assembles an FTE + tools + guard + loop —
  the top-level orchestrator used by the CLI/API/demos.

**Definition of Done:** 58 tests pass, including an e2e proving a denied tool
never executes and the denial is written to the ledger. ruff-clean, black-clean.

**Assumptions flagged**

- Only the tool-call and resource control families are wired now; input,
  execution, memory, collaboration and output checks are added in Phases 4–7 as
  those components arrive (the engine already dispatches by action kind).
- Tool-grant enforcement moved from the loop's default gate into the engine, so
  denials are now uniformly audit-logged.

---

## Phase 4 — Component 3: Context (done)

**Delivered**

- `harness/context/builder.py`: `build_system_content()` layers identity+intent,
  the system prompt, static context, and retrieved knowledge (RAG slot, Phase 6);
  `ContextBuilder.assemble()` applies the history strategy to the running messages.
- `harness/context/history.py`: pluggable `HistoryStrategy` — `FullHistory`,
  `WindowedHistory`, and `CompactingHistory` (collapses the middle into a summary;
  a real LLM summariser can be injected without touching the loop).
- `harness/context/sanitize.py`: untrusted-content defence (ASI01/LLM01) —
  `detect_injection` + `strip_untrusted` redact instruction-override attempts
  line-by-line and cap length, preserving legitimate content.
- `harness/guardrails/checks/input_check.py`: denies over-`max_chars` input.
- The ReAct loop now uses a `ContextBuilder` and an `observation_filter`;
  `runtime.build_agent` sanitises untrusted tool output per the FTE's profile.

**Definition of Done:** 66 tests pass (incl. e2e proving a poisoned file is read
back REDACTED, never as an override). ruff-clean, black-clean.

**Assumptions flagged**

- The default summariser for `CompactingHistory` is a deterministic placeholder
  (message-count elision) so tests stay offline; an LLM summariser is a drop-in.
- Injection detection is a conservative pattern set (a soft defence); the hard
  defences remain least agency + sandboxing.

---

## Phase 5 — Component 4: Environment (sandbox) (done)

**Delivered**

- `harness/environment/sandbox.py`: `Sandbox` enforces the shell allow/deny wall
  in code (ASI05), then delegates to a runner. `DockerSandboxRunner` (disposable,
  labelled, bind-mounted `/work`, network-off by default, orphan cleanup) is the
  production boundary; `LocalSandboxRunner` is an explicit DEV/TEST fallback.
- `harness/environment/Dockerfile.sandbox`: the separate sandbox image (nmap,
  dnsutils, curl, whatweb, ripgrep, python), non-root.
- The `bash` tool now executes only through a sandbox bound to the session; with
  no sandbox attached it refuses (shell never runs in the control plane).
- `harness/guardrails/checks/execution_check.py` (ASI05) + `autonomy_check.py`
  (ASI09/10, human-approval gating) added to the engine's default checks.
- `harness/environment/scope.py`: the **Scope Authorization Gate** — a persisted
  `ScopeStore` of human-approved targets. CLI: `agentfortress scope
  authorize|list|revoke`.

**Definition of Done:** 77 tests pass (deny-listed command blocked in the loop,
allowed command runs, bash refused without a sandbox, scope round-trip, approval
gate). ruff-clean, black-clean, offline.

**Assumptions flagged**

- Automated tests use `LocalSandboxRunner` (no Docker in CI); the Docker runner
  and `Dockerfile.sandbox` are exercised manually. Per-domain egress restriction
  is enforced at the tool layer + scope gate; container networking is off by
  default (deny) and on for scope-only/allowlist.

---

## Phase 6 — Component 5: Memory (done)

**Delivered**

- `harness/memory/embeddings.py`: a deterministic, dependency-free hashing
  embedding + cosine (swappable for a real model in one line).
- `harness/memory/vector.py`: an in-process `VectorStore` where every entry has
  a `source` and `trusted` flag; retrieval excludes untrusted (quarantined)
  content by default (ASI06).
- `harness/memory/findings.py`: `FindingsStore`, an append-only JSONL of
  structured findings per engagement.
- `harness/memory/manager.py`: `MemoryManager` — the harness-owned writer.
  `remember` (trusted synthesis, sanitised), `ingest` (external content under the
  memory policy: quarantine or refuse), `recall`, and a `consolidate` write
  trigger.
- Tools `recall`, `remember`, `web_search` (results ingested as UNTRUSTED).
- `harness/guardrails/checks/memory_check.py` (ASI06) added to the engine.
- `runtime.build_agent` auto-provisions memory when an FTE declares `long_term`.

**Definition of Done:** 85 tests pass (remember→recall round-trip, untrusted web
results quarantined, memory policy enforced). ruff-clean, black-clean, offline.

**Assumptions flagged**

- The embedding is a hashing bag-of-words (offline, deterministic); a production
  deployment injects a real embedding model via `VectorStore(embed_fn=...)`.
- `web_search` uses a pluggable provider from `ctx.extras`; there is no default
  network searcher (tests inject a fake), so the tool fails closed when none is
  configured.

---

## Phase 7 — A2A collaboration (done)

**Delivered**

- `harness/a2a/cards.py`: `AgentCard` discovery metadata (role, icon, intent,
  skills, callable?) — analogous to `/.well-known/agent-card.json`.
- `harness/a2a/identity.py`: `FortressIdentity` — HMAC-SHA256 message signing with
  a persisted fortress key (ASI07).
- `harness/a2a/message.py`: signed, size-bounded `A2AMessage` envelope.
- `harness/a2a/broker.py`: `A2ABroker` — the gatehouse. Every delegation is
  evaluated against the **caller's** profile (interaction matrix default-deny,
  callable flag, delegation-depth cap — ASI07/ASI08), signed+verified, run at
  depth+1 via an injected agent factory, and audit-logged.
- `harness/guardrails/checks/collaboration_check.py` added to the engine.
- `delegate(role, task)` tool; `runtime.build_broker` wires a broker whose agent
  factory builds guarded agents per role (so nested delegation is itself capped).

**Definition of Done:** 94 tests pass (Recon→Scanner allowed, Reporter refused,
non-callable + depth cap refused, delegations audited). ruff/black clean, offline.

**Assumptions flagged**

- Signing uses a symmetric fortress key (HMAC) rather than per-agent asymmetric
  keys/mTLS; sufficient for a single-fortress trust domain, and the envelope is
  ready to carry stronger credentials later.

---

## Phase 8 — Component 6: Observability + Audit (done)

**Delivered**

- `harness/observability/tracing.py`: `Tracer`/`Trace`/`Span` — one trace-id per
  session, a span (with duration + attributes) per model/tool call, persisted to
  the trace dir.
- `harness/observability/metrics.py`: `Metrics` — model/tool call counts, tokens
  in/out, latency, estimated cost from an operator-tunable price table (LLM10).
- `harness/observability/observer.py`: `SessionObserver` + `ObservedLLM` — the
  glue that times model calls, records tool spans, and writes structured
  `model_call`/`tool_call` log lines to the ledger. Entirely optional.
- `harness/observability/evals.py`: a small evals harness + built-in red-team
  checks (denied tool blocked, injection neutralised, deny beats allow).
- CLI: `agentfortress audit` (ledger tail) and `agentfortress evals`.
- `runtime.build_agent` accepts an `observer` and wraps the model client.

**Definition of Done:** 100 tests pass (a full run is traced, metered and
audited; evals pass). ruff-clean, black-clean, offline.

**Assumptions flagged**

- Cost is estimated from a small default price table (self-hosted = free);
  operators tune `PRICES`. Spans are duration-based (not distributed tracing);
  the JSON trace files are ready for a UI timeline (Phase 10).

---

## Phase 9 — The pentest crew (first tenant) (done)

**Delivered** — six portable FTE folders under `ftes/pentest/`, each built from
the template, that the **generic** harness runs unchanged:

| FTE | Icon | Profile | Tools (grant) |
|-----|------|---------|---------------|
| Pentest Lead | 🎖 | read-only | read, write, delegate, recall |
| Recon | 🐰 | read-only | read, write, http_get, dns_lookup, remember, delegate |
| Scanner | 🔍 | pentest-active | bash, write, remember, delegate |
| Enumerator | 🧩 | pentest-active | bash, write, remember, delegate |
| Vuln Analyst | 🧪 | read-only | read, recall, web_search, write, remember, delegate |
| Reporter | 📝 | read-only | read, write, recall |

- The registry now discovers FTEs at any depth (`rglob`), so a crew can live in a
  subfolder while each member stays a self-contained, portable folder.
- Least agency verified: every crew grant is a subset of its profile's allow-list.
- Wired to the shipped interaction matrix (Lead → each stage; the linear
  Recon→Scanner→Enumerator→Vuln Analyst→Reporter chain; Reporter asks no one).
- `delegate` added to `pentest-active` so active roles can pass work down-chain.

**Definition of Done:** 104 tests pass (crew discovery, least-agency check, matrix
chain, Lead→Recon delegation e2e). ruff-clean, black-clean, offline.

**Assumptions flagged**

- Active scanning tools (nmap/whatweb) run only in the Docker sandbox; the
  offline tests drive the crew with scripted models, so no real scanning occurs.
  A live run needs the sandbox image built and a human-authorized scope.

---

## Phase 10 — Enterprise UI (FastAPI + React) (done)

**Delivered**

- `api/main.py`: the FastAPI backend. Read endpoints (`/api/fortress`, `/ftes`,
  `/guardrails`, `/matrix`, `/audit`, `/findings/{id}`, `/report/{id}`,
  `/traces`, `/evals`) and action endpoints (`/scope` authorize+list,
  `/ftes/validate` import preflight, `/session/run`, `/session/stream` SSE).
  Sessions run through `runtime.build_agent`, so the **same guardrail engine
  enforces server-side** — the client is never trusted.
- `web/`: the React + Vite + TypeScript + Tailwind SPA (Dashboard with live run,
  Guardrails, Matrix, Scope Authorization, Audit, Evals, Agent Import), an
  `api.ts` client, a `Dockerfile` (build → nginx, proxying `/api`), and dev/build
  instructions.
- `api/static/index.html`: a self-contained, zero-build dashboard served at `/`
  when `web/dist` is absent — so the UI works even without a Node toolchain.
- `docker-compose.yml`: `api` (uvicorn) + `web` (nginx SPA) services.

**Definition of Done:** 112 tests pass (the API is tested offline via FastAPI's
`TestClient` — health, fortress, FTEs, guardrails, matrix, evals, scope,
validate, dashboard). ruff-clean, black-clean.

**Assumptions flagged**

- The React SPA source is delivered but not built here (no Node toolchain in this
  environment); `docker compose` builds it. The bundled static dashboard is the
  tested, always-available UI. The live `/session/*` endpoints need a configured,
  reachable backend and are not covered by the offline suite.

---

## Phase 11 — Import experience & docs (done)

**Delivered**

- CLI `agentfortress fte validate <folder>` (schema + fortress cross-check) and
  `agentfortress fte import <folder> [--name --force]` (refuse-then-copy an
  invalid manifest is never imported — ASI04).
- `docs/SECURITY.md`: the full ASI01–ASI10 + LLM risk→control mapping table, each
  control pointing at the module that enforces it.
- `demo.py` + `agentfortress demo <domain>`: the final, offline end-to-end
  engagement — human scope authorization → Lead orchestrates recon → scan →
  enumerate → analyze → report — with findings persisted, a report written, and
  every action audited. `ftes/_template/README.md` documents the import contract.

**Definition of Done:** 116 tests pass (the full authorized engagement e2e + the
import CLI). ruff-clean, black-clean, offline.

---

## Global Definition of Done — status

- ✅ `git clone` + `docker compose up` brings up api + web (control-plane image
  separate from the sandbox image).
- ✅ All six components implemented, each with tests + an infographic.
- ✅ Guardrail engine enforces every profile block; denied actions never execute
  and are audit-logged; deny-list beats allow-list; fail-closed proven by tests.
- ✅ A new AI FTE drops in by copying `ftes/_template/`, validated/imported via
  CLI and UI, with zero changes to `harness/`.
- ✅ The interaction matrix governs all delegation (default deny) with a
  delegation-depth cap.
- ✅ The pentest crew completes an authorized, scoped, human-approved
  recon→scan→enum→analyze→report run, fully audited (`agentfortress demo`).
- ✅ `docs/SECURITY.md` contains the risk→control mapping table.
