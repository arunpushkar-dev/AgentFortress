<p align="center">
  <img src="docs/assets/landing/hero.png" alt="AgentFortress — the control plane for AI agents in the enterprise" width="100%">
</p>

<p align="center">
  <a href="https://github.com/arunpushkar-dev/AgentFortress/actions/workflows/ci.yml"><img src="https://github.com/arunpushkar-dev/AgentFortress/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/license-BSL%201.1-6B74C9" alt="License: BSL 1.1">
  <img src="https://img.shields.io/badge/python-3.11%2B-5B78C9" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/security-OWASP%20Agentic%20aligned-3FA877" alt="OWASP Agentic aligned">
  <img src="https://img.shields.io/badge/deploy-self--hosted-3C92B4" alt="Self-hosted">
</p>

<p align="center">
  <b>Run any AI agent inside a hardened harness where every action is governed by code — not by trusting the model.</b><br>
  Secure by design. Vendor-neutral. Self-hosted. Fully audited.
</p>

---

## The question every leadership team is now facing

A year ago, the question was whether AI could *answer* well. Today organisations are
deploying AI that **acts** — agents that query databases, call internal APIs, run
code, move money, send email, and hand work to other agents.

That shift from *answering* to *acting* is the most valuable move in enterprise
technology this decade. It is also the one that skips a question we have always
asked of every other actor in our systems:

> **Who is actually in control of what these agents can do?**

Humans are governed by identity, least privilege, approvals and audit trails.
Software is governed by change control, testing and release gates. **AI agents
fall in the gap between the two — and inherit the safeguards of neither.** A single
agent that can read sensitive data, is exposed to untrusted content, and can reach
the outside world is one crafted instruction away from an incident.

**AgentFortress closes that gap.**

---

## What it is

AgentFortress is a **generic, self-hosted control plane** — *the fortress* — in
which any number of specialist agents (**"AI FTEs"**) run under guardrails that are
**enforced in code, outside the model.** The harness supplies the runtime, decides
what each agent may do, governs which agents may talk to which, and records every
decision to a tamper-evident ledger. Agents are the residents; the fortress is the
security boundary they all live inside — and it works the same whether an agent was
built in-house or imported from another team or vendor.

<p align="center">
  <img src="docs/assets/landing/governance.png" alt="Three layers of governance around every agent: Prompt Firewall, Guardrail Engine, Output Guard — over an immutable audit ledger" width="100%">
</p>

The principle is simple and deliberate: **a control an agent can be talked out of
is not a control — it is a request.** So the decision lives in deterministic code
the model cannot reach. Every action is judged *before* it runs; anything
ambiguous is denied and logged (*fail-closed*).

---

## Why it matters

| For the business | What AgentFortress delivers |
|---|---|
| **Visibility & control** | One place that knows — and decides — what every agent is allowed to do. Add an agent, and it is governed automatically. |
| **Risk reduction** | Structural defence against the real failure modes: prompt injection, data exfiltration, runaway cost, and unauthorized actions. |
| **Compliance & assurance** | A complete, **tamper-evident audit trail** of every model call, tool call, inter-agent message and policy decision — evidence, not promises. |
| **Data sovereignty** | **Self-hosted.** Runs in your own perimeter with `docker compose up`; your data never has to leave it. |
| **No lock-in** | Vendor-neutral. The same harness drives any model backend and governs agents built in any language or framework. |
| **Future-proof** | Guardrails, backends, permissions and policies are **configuration** — they evolve without re-engineering the platform. |

<p align="center">
  <img src="docs/assets/landing/capabilities.png" alt="Enterprise-grade capabilities: Guardrail Engine, Prompt Firewall, Output Guard, Agent-to-Agent Governance, Agent Auto-Onboarding, Observability & Audit" width="100%">
</p>

AgentFortress is aligned with the **OWASP Top 10 for Agentic Applications** and the
widely-cited **"lethal trifecta"** risk model (private data + untrusted content +
external communication) — each leg of which is addressed by a control above,
enforced in code.

---

## See it run (one command, fully offline)

```bash
pip install -r requirements.txt && pip install -e .
agentfortress demo example.com       # a complete, governed engagement — no keys, no network
```

This runs an end-to-end, authorized engagement (recon → scan → enumerate → analyze
→ report) with a deterministic model and a local sandbox, so you can watch the
orchestration, the delegation matrix, and the audit ledger in action without any
external dependencies.

---

<details>
<summary><b>For engineers — quick start, architecture & principles</b></summary>

### Quick start

```bash
# Local (Python 3.11+)
pip install -r requirements.txt
pip install -e .
cp .env.example .env               # keys only for the backends you use

agentfortress configure            # validate & display the whole fortress config
agentfortress list                 # list the AI FTEs discovered under ftes/
agentfortress setup _template      # pick & persist a backend for an FTE (wizard)
agentfortress chat  _template      # start a stateful session
agentfortress scope authorize example.com   # human-approve a target scope
agentfortress evals                # run the built-in guardrail red-team checks
agentfortress audit --verify       # view & cryptographically verify the ledger
agentfortress demo example.com     # full offline recon→scan→enum→analyze→report

# Web UI + API
uvicorn api.main:app               # http://localhost:8000 (bundled dashboard)

# Docker (no host pollution)
docker compose run --rm control configure
```

### How it's built

Two worlds, kept strictly apart:

- **`harness/`** is the **generic fortress** — the runtime, the guardrail engine,
  the Prompt Firewall, the Output Guard, the A2A broker, observability and audit.
  It never contains tenant- or domain-specific logic.
- **`ftes/<name>/`** are **portable agent folders** (`agent.yaml` +
  `system_prompt.md` + optional tools/knowledge). An FTE is self-contained: zip a
  folder, drop it into another fortress, and it runs — **zero** changes to
  `harness/`.
- **`settings/`** is the operator-editable control plane: backends and budgets
  (`harness.yaml`), guardrail profiles (`guardrails/`), and who-may-delegate-to-whom
  (`interaction_matrix.yaml`).

| Path | What lives here |
|------|-----------------|
| `settings/` | Operator-editable YAML: harness, guardrail profiles, interaction matrix |
| `harness/` | The generic fortress — six components + guardrail engine + firewall + output guard + A2A broker + onboarding |
| `ftes/` | Portable agent folders. Copy `_template/` to add one; `pentest/` is the first crew |
| `api/` · `web/` | FastAPI backend + bundled dashboard + React SPA source |
| `docs/` | Security model, guardrail docs, article series, infographics |
| `tests/` | Offline `pytest` suite (no network, no keys, no Docker required) |

### Principles (non-negotiable)

1. **Generic & reusable** — no tenant-specific logic in `harness/`.
2. **Portable agents** — an AI FTE is one self-contained folder.
3. **Security-first / least agency** — minimum tools, permissions, autonomy, peers. Default deny.
4. **Hard vs soft constraints** — critical limits enforced in *code*, not requested in a prompt.
5. **Fail-closed** — on any ambiguity or error, deny and log. Deny-list beats allow-list.
6. **Everything auditable** — every model/tool/inter-agent/guardrail decision hits an append-only, tamper-evident ledger.
7. **Configurable, not hard-coded** — backends, guardrails, grants and the matrix are all settings.
8. **Transportable** — the whole system runs from Docker.
9. **Platform & framework independent** — import, integrate and govern agents built on *any* stack (Claude Code, Codex, Google Antigravity, LangChain, LangGraph, …) without modifying their source. A permanent architectural invariant; every change is regression-tested against it.

### Status

Built incrementally; **all 11 phases complete** (scaffold → loop → tools → guardrail
engine → context → sandbox → memory → A2A → observability → pentest crew →
enterprise UI & import). The offline test suite is green (**296 passed**),
ruff-clean and black-formatted, and enforced on every push by CI. Security
hardening is tracked as an ongoing, documented improvement process under
[`docs/improvement/`](docs/improvement/).

### Learn more

- [`docs/SECURITY.md`](docs/SECURITY.md) — the security model & OWASP mapping
- [`docs/PROMPT_GUARDRAILS.md`](docs/PROMPT_GUARDRAILS.md) · [`docs/OUTPUT_GUARDRAILS.md`](docs/OUTPUT_GUARDRAILS.md) · [`docs/AGENT_ONBOARDING.md`](docs/AGENT_ONBOARDING.md)
- [`docs/articles/`](docs/articles/) — a plain-language article series on governing AI agents
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — quality gates & architecture rules

### Development

```bash
python -m pytest -q          # offline test suite (no keys)
python -m ruff check .       # lint
python -m black .            # format
```

</details>

---

## License

AgentFortress is **source-available** under the **Business Source License 1.1**
([`LICENSE`](LICENSE)): you may read, modify, and self-host it, and use it in
production **except** to offer it to third parties as a hosted/managed service that
competes with the Licensor. Each version converts to **Apache-2.0** on its Change
Date (**2030-12-27**). For other arrangements, contact the Licensor.

To report a vulnerability, see [`SECURITY.md`](SECURITY.md).
