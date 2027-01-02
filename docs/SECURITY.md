# AgentFortress — Security Model

The fortress is the security boundary. Agents (AI FTEs) are residents; the walls
(guardrails), gatehouse (A2A broker), and ledger (audit) are the fortress. Hard
constraints are enforced in **code**, never merely requested in a prompt.

## Design laws

1. **Least agency** — every FTE gets the minimum tools, permissions, autonomy and
   peers its job needs. Default deny.
2. **Hard vs soft** — critical limits live in code (the walls). If an agent must
   not do X, it is not *given* the ability to do X.
3. **Fail-closed** — on any guardrail ambiguity or engine error, deny and log.
   Deny-list always beats allow-list.
4. **Everything auditable** — every model call, tool call, inter-agent message and
   guardrail decision is appended to an immutable ledger.

## Standards this design is grounded in

- **OWASP Top 10 for Agentic Applications 2026 (ASI01–ASI10)** — primary taxonomy.
- **OWASP Top 10 for LLM Applications 2025** — esp. LLM01, LLM02, LLM05, LLM06, LLM10.
- **NIST AI RMF (AI 600-1 GenAI profile)** and **ISO/IEC 42001** — governance.
- **MITRE ATLAS** — adversarial technique reference for the evals harness.
- **“Least Agency”** (OWASP) and the **“lethal trifecta”** (private data +
  untrusted content + external comms) — architectural guardrails.
- **A2A protocol** (agent cards, signed messages) and **MCP** — inter-agent/tool design.

## Risk → control mapping

| Risk | Control in AgentFortress | Where in code |
|------|--------------------------|---------------|
| ASI01 Goal Hijack / LLM01 Injection | input filters, untrusted-instruction stripping, size cap, intent injected for drift reference | `context/sanitize.py`, `guardrails/checks/input_check.py` |
| ASI02 Tool Misuse / LLM06 Excessive Agency | per-FTE tool allow-list (least agency) + profile allow/deny (deny wins); **argument screening** — control/NUL bytes, path traversal / absolute paths on path-typed args, and oversize args are denied at the gate (`per_tool_arg_validation`) before the tool runs | `guardrails/checks/tools_check.py`, `guardrails/checks/tool_args_check.py`, `tools/registry.py` |
| ASI03 Identity & Privilege Abuse | no host-credential inheritance, scoped identities, keys read from env by name only | `guardrails/profiles.py` (identity block), `config.py` |
| ASI04 Supply Chain | pinned deps, `apiVersion`/`kind` gate on manifests, import validation before copy | `requirements.txt`, `fte/manifest.py`, `cli.py fte import` |
| ASI05 Unexpected Code Execution (RCE) | sandbox-required, shell allow/deny (deny wins), disposable Docker sandbox, egress control | `environment/sandbox.py`, `guardrails/checks/execution_check.py` |
| ASI06 Memory/Context Poisoning | source validation, quarantine untrusted (indexed, not retrievable), harness-owned writes | `memory/vector.py`, `memory/manager.py`, `guardrails/checks/memory_check.py` |
| ASI07 Insecure Inter-Agent Comms | HMAC-signed messages, interaction matrix (default deny), size bounds, audit | `a2a/identity.py`, `a2a/broker.py`, `guardrails/checks/collaboration_check.py` |
| ASI08 Cascading Failures | delegation-depth cap, per-turn tool-call cap | `guardrails/checks/collaboration_check.py`, `resources_check.py` |
| ASI09 Human-Agent Trust Exploitation | human-approval gates (scope authorization, first active scan), output provenance in the ledger | `environment/scope.py`, `guardrails/checks/autonomy_check.py` |
| ASI10 Rogue Agents | behavioral scope + kill-switch (profile), immutable audit, per-session isolation | `guardrails/profiles.py` (autonomy block), `observability/audit.py` |
| LLM02/LLM05 Leakage / Output | secret/PII redaction flags + output pattern blocks (profile), sanitisation in logs; **network egress enforcement (default-deny; `deny`/`allowlist`/`scope-only`) on every outbound tool call & sandbox URL — the exfiltration/SSRF leg of the lethal trifecta, gated in code before the call runs** | `guardrails/profiles.py` (output block), `context/sanitize.py`, `guardrails/checks/network_check.py`, `guardrails/engine.py` (`SessionGuard`) |
| LLM10 Unbounded Consumption | per-turn tool-call cap + per-session cost/token/wall-clock budgets (enforced at the gate, audited, and as a pre-model-call loop stop), step budget, metrics visibility | `guardrails/checks/resources_check.py`, `guardrails/engine.py` (`SessionGuard.budget_status`), `loop/react.py`, `observability/metrics.py` |

## The guardrail engine

A single engine (`harness/guardrails/engine.py`) evaluates every attempted
**action** (tool call, sandbox command, memory write, delegation, input) against
the FTE's **profile**, returning `allow` / `deny` / `needs_approval` and logging
the decision. Checks are independent modules (one per control family) that
abstain on action kinds they do not own; the engine combines them with **deny
wins, then needs_approval, then allow, else deny** (fail-closed).

## Verifying the controls

- `pytest` — the suite proves denied tools never run, deny beats allow, injection
  is neutralised, shell walls hold, memory is quarantined, the matrix + depth cap
  govern delegation, and every decision is audited.
- `agentfortress evals` — the red-team eval harness (extend with MITRE ATLAS cases).
- `agentfortress audit` — inspect the immutable decision ledger.

## Prompt governance (the Prompt Firewall)

A dedicated, Fortress-owned subsystem (`harness/guardrails/prompt/`) governs how
prompts are built and what reaches the model. It is a clean extension of the
guardrail engine: same `allow / deny / needs_approval` decisions, same fail-closed
rule, same audit ledger. It runs before **every** model call (Manager,
specialists, A2A-delegated agents) and is enforced in code, not by asking the
model to behave. See [`docs/PROMPT_GUARDRAILS.md`](PROMPT_GUARDRAILS.md).

| Prompt risk | Control | Where |
|-------------|---------|-------|
| Hidden/injected instructions in untrusted content (ASI01/LLM01) | hidden-prompt detection | `prompt/injection.py` |
| Data posing as policy/authority | policy-injection detection | `prompt/policy.py` |
| Jailbreak / control override (ASI09/10) | jailbreak detection | `prompt/jailbreak.py` |
| Role escalation via prompting (ASI03) | role separation (role bound to registry) | `prompt/role_separation.py` |
| Override of core instructions | instruction locking (hash + immutable) | `prompt/instruction_lock.py` |
| Cross-session / cross-agent / unauthorized context | context boundary (requested ⊆ permitted) | `prompt/context_boundary.py` |
| Lower-trust overriding higher-trust segments | system-prompt isolation + trust hierarchy | `prompt/system_isolation.py`, `prompt/models.py` |
| Malicious/unauthorized templates | template validation (fail-closed) | `prompt/template_validation.py` |
| Unsafe prompt rewriting | rewriting validation (allowed ops only) | `prompt/rewriting.py` |

Ownership: the FTE **declares** (role, template, protected instructions, requested
context, rewrite ops) in its portable `agent.yaml`; the Fortress **enforces** via
`settings/guardrails/prompt.yaml` (mandatory, tighten-only down the precedence
chain: Fortress → profile → FTE → session). An FTE cannot disable or weaken a
mandatory control — there is no field for it, and a profile that tries is rejected
at load.
