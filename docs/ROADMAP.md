# AgentFortress — Roadmap

Built incrementally, **one Harness Component at a time**. Each phase ships with:
code + unit tests + one offline mocked-LLM end-to-end test + an infographic under
`docs/infographics/` + updated docs + a single commit. We pause for review after
each phase.

| Phase | Focus | Status |
|-------|-------|--------|
| **0** | **Scaffold** — repo layout, Pydantic settings loaders, backend catalog, Dockerfile + compose, CLI (`list`, `backends`, `chat`, `configure`) | ✅ done |
| 1 | **Component 1: Loop** — provider-agnostic LLM client; AI FTE manifest loader + registry; per-FTE backend wizard (persisted); bare stateful loop | ⬜ next |
| 2 | **Component 2: Tools** — `@tool` registry + auto-schema; core tools; loop → ReAct with step budget; per-FTE tool grants | ⬜ |
| 3 | **Guardrail engine (foundation)** — profile schema + loader + `engine.evaluate(action, profile)`; tool-call checks; denied tool never runs and is audit-logged | ⬜ |
| 4 | **Component 3: Context** — context builder (prompt layers + history + tool results + intent); history strategy; input guardrails (injection filter, untrusted-instruction stripping) | ⬜ |
| 5 | **Component 4: Environment** — disposable Docker sandbox, scoped bind-mount, orphan cleanup; execution guardrails; **Scope Authorization Gate** | ⬜ |
| 6 | **Component 5: Memory** — short-term session + long-term findings store; RAG with source validation; web search; memory guardrails (ASI06) | ⬜ |
| 7 | **A2A collaboration** — Agent Card registry; `delegate` tool; interaction-matrix enforcement; signed messages; delegation-depth cap | ⬜ |
| 8 | **Component 6: Observability + Audit** — model/tool logs; traces; token/latency/cost metrics; append-only audit ledger; evals | ⬜ |
| 9 | **The pentest crew** — Recon, Scanner, Enumerator, Vuln Analyst, Reporter, Pentest Lead from the template; wire the matrix | ⬜ |
| 10 | **Enterprise UI** — FastAPI + React screens (dashboard, engagement view, guardrails, scope auth, findings, audit, import) | ⬜ |
| 11 | **Import experience & docs** — `fte validate/import` CLI; `docs/SECURITY.md` risk→control table; final end-to-end demo | ⬜ |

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
