# 🏰 AgentFortress

A generic, self-hosted, Docker-based **agentic harness** — the *fortress* — in
which many specialist agents (**AI FTEs**) run safely. The harness supplies the
runtime, enforces guardrails, and brokers which agents may talk to which. Agents
are the residents; the fortress is the security boundary they all live inside.

> **One rule above all:** the harness never knows what an FTE *does*. A Recon
> agent, a Scanner, and a future Data Analyst all ride the identical loop, tools,
> sandbox, memory, observability, and guardrail engine. That is what *generic*
> means.

The first crew to live inside it is an **authorized penetration-testing team**
(recon → scanning → enumeration → vuln analysis → reporting) — but nothing in
`harness/` is pentest-specific.

---

## The mental model

```
┌───────────────────────── THE FORTRESS (harness) ──────────────────────────┐
│  Walls = guardrails · Gatehouse = A2A broker · Ledger = audit log          │
│                                                                            │
│   6 CORE COMPONENTS          PLATFORM LAYERS                               │
│   1 Loop                     · AI FTE runtime (icon · intent · context)    │
│   2 Tools                    · A2A collaboration + interaction matrix       │
│   3 Context                  · Guardrail engine (OWASP-ASI aligned)         │
│   4 Environment (sandbox)    · Settings & config store                     │
│   5 Memory                   · Observability + immutable audit             │
│   6 Observability                                                          │
│                                                                            │
│   Residents: 🐰 Recon  🔍 Scanner  🧩 Enumerator  🧪 Vuln Analyst           │
│              📝 Reporter  🎖 Pentest Lead                                    │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Quick start

### Local (Python 3.11+)

```bash
pip install -r requirements.txt
pip install -e .

cp .env.example .env          # fill in keys only for the backends you use

agentfortress configure       # validate & display the whole fortress config
agentfortress backends        # show the LLM backend catalog
agentfortress list            # list the AI FTEs discovered under ftes/

agentfortress setup _template # pick & persist a backend for an FTE (wizard)
agentfortress chat  _template # start a stateful session with that FTE

agentfortress tools            # list the core tools
agentfortress scope authorize example.com   # human-approve a target scope
agentfortress fte validate ftes/_template   # validate a portable FTE folder
agentfortress evals            # run the built-in guardrail red-team checks
agentfortress audit            # view the immutable decision ledger
agentfortress demo example.com # full offline recon→scan→enum→analyze→report demo
```

### Web UI

```bash
uvicorn api.main:app --reload      # http://localhost:8000 (bundled dashboard)
# or the full React SPA: cd web && npm install && npm run dev
```

### Docker

```bash
docker compose run --rm control configure
```

`git clone` + `docker compose up` brings the fortress up on a clean machine with
no host pollution.

---

## The Manager (orchestrator)

AgentFortress ships with a built-in **Manager** — the default agent you talk to, always present (even with an empty `ftes/`). It knows every AI FTE in the harness: each agent's role and purpose are injected into the Manager's context as a live **team roster**, so when you add an agent (drop a folder in `ftes/`), the Manager automatically knows about it. On request it **activates** the right specialist(s) via the A2A `delegate` tool — governed by the interaction matrix (the Manager holds the `"*"` wildcard), each agent's guardrail profile, the delegation-depth cap, and the audit ledger. In the UI it's pinned first, tagged *orchestrator*.

---

## Prompt Firewall (prompt security)

Beyond the action-level guardrail engine, a Fortress-owned **Prompt Firewall** (`harness/guardrails/prompt/`) governs prompt construction and everything that reaches the model - deterministically, before every model call. The FTE *declares* its role, template, protected instructions, requested context and rewrite ops (an optional `prompt:` block in its portable `agent.yaml`); the Fortress *enforces* trust boundaries, instruction locking, role separation, context limits, and injection/jailbreak/policy detection via `settings/guardrails/prompt.yaml`. An FTE can never weaken a mandatory control. See [`docs/PROMPT_GUARDRAILS.md`](docs/PROMPT_GUARDRAILS.md).

---

## Repository layout

| Path | What lives here |
|------|-----------------|
| `settings/` | **Operator-editable** YAML: `harness.yaml`, `guardrails/` profiles, `interaction_matrix.yaml` |
| `harness/` | **The generic fortress** — no tenant logic. Six components + guardrail engine + FTE runtime + A2A broker |
| `ftes/` | **Portable agent folders.** Copy `_template/` to add one; `pentest/` is the first crew |
| `api/` `web/` | FastAPI backend + React SPA (Phase 10) |
| `docs/` | `ROADMAP.md`, per-phase infographics (`infographics/_generate.py`) |
| `tests/` | `pytest` suite — unit + one offline, mocked-LLM end-to-end test per phase |

---

## Principles (non-negotiable)

1. **Generic & reusable** — no tenant-specific logic in `harness/`.
2. **Portable agents** — an AI FTE is one self-contained folder; zip and drop it in.
3. **Security-first / least agency** — minimum tools, permissions, autonomy, peers. Default deny.
4. **Hard vs soft constraints** — critical limits enforced in *code*, not merely requested in a prompt.
5. **Fail-closed** — on any guardrail ambiguity or error, deny and log. Deny-list beats allow-list.
6. **Everything auditable** — every model/tool/inter-agent/guardrail decision hits an append-only ledger.
7. **Configurable, not hard-coded** — backends, guardrails, grants, and the matrix are all settings.
8. **Transportable** — the whole system runs from Docker.

---

## Build status

Built incrementally, one component at a time. See [`docs/ROADMAP.md`](docs/ROADMAP.md).

- ✅ **Phase 0 — Scaffold**: layout, Pydantic settings loaders, backend catalog, CLI, Docker.
- ✅ **Phase 1 — Component 1: Loop**: provider-agnostic LLM client, FTE manifest loader + registry, per-FTE backend wizard, bare stateful loop.
- ✅ **Phase 2 — Component 2: Tools**: `@tool` auto-schema registry, core tools, ReAct loop, per-FTE tool grants.
- ✅ **Phase 3 — Guardrail engine**: full profile schema, `engine.evaluate`, deny-beats-allow, fail-closed, audit ledger.
- ✅ **Phase 4 — Component 3: Context**: layered context builder, pluggable history, untrusted-content sanitisation.
- ✅ **Phase 5 — Component 4: Environment**: disposable Docker sandbox, execution guardrails, Scope Authorization Gate.
- ✅ **Phase 6 — Component 5: Memory**: findings store, embedded RAG with source validation, web-search tool.
- ✅ **Phase 7 — A2A collaboration**: agent cards, delegate tool, matrix enforcement, signed messages, depth cap.
- ✅ **Phase 8 — Component 6: Observability + Audit**: traces, metrics, immutable ledger, evals harness.
- ✅ **Phase 9 — The pentest crew**: six portable FTEs (Lead, Recon, Scanner, Enumerator, Vuln Analyst, Reporter).
- ✅ **Phase 10 — Enterprise UI**: FastAPI backend + React SPA (dashboard, guardrails, scope, audit, findings, import).
- ✅ **Phase 11 — Import experience & docs**: `fte validate/import` CLI, `docs/SECURITY.md`, full `demo` engagement.

**All 11 phases complete.** 116 tests pass, ruff-clean, black-formatted. See [`docs/SECURITY.md`](docs/SECURITY.md) and [`docs/ROADMAP.md`](docs/ROADMAP.md).

---

## Development

```bash
python -m pytest -q          # run the test suite (offline, no keys)
python -m ruff check .       # lint
python -m black .            # format
python docs/infographics/_generate.py   # regenerate infographics
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the quality gates and architecture
rules, and [`SECURITY.md`](SECURITY.md) to report a vulnerability.

## License

AgentFortress is **source-available** under the **Business Source License 1.1**
([`LICENSE`](LICENSE)) — you may read, modify, and self-host it, and make
production use **except** offering it to third parties as a hosted/managed service
that competes with the Licensor. Each version converts to **Apache-2.0** on its
Change Date (**2030-12-27**). For other arrangements, contact the Licensor.
