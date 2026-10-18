# Output Guardrails

Where the [Prompt Firewall](PROMPT_GUARDRAILS.md) governs what reaches the model,
the **Output Guard** governs what leaves it. Same ownership split, enforced in
**code**, outside the model:

> **Agent creates content. Fortress governs release.**
> Agent declares the shape of its output — Fortress validates it. Agent produces
> text — Fortress strips secrets and PII, blocks disallowed policy/topics,
> checks grounding, and appends mandated disclaimers before anyone sees it.
> **No FTE can disable or weaken an output control.**

## 1. Architecture

```
                FTE  ──▶  LLM
                 │
          raw candidate output
                 │
                 ▼
      ┌─────────────────────────────┐
      │ AGENT FORTRESS               │   deterministic, outside the model
      │   Output Guard pipeline      │
      │   Validate · Sanitize/Redact │
      │   Policy · Grounding · Audit │
      └──────────────┬──────────────┘
             governed, released output
                 │
                 ▼
     CONSUMER  (User / API / A2A / Report / Artifact / Notification)
```

Every **FINAL** the loop produces is released **only** through the guard
(`loop/react.ReActAgent._finalize`); the budget-exhausted stop path goes through
it too. The guard is wired in `runtime.build_agent`, so Manager, specialists, and
A2A-delegated agents are all governed — a delegated agent releases on the `a2a`
channel. The pipeline runs in a fixed order on a shared `PipelineContext` (parse
once, reuse), applies transformations in place, then **re-validates** after any
transform so a redaction cannot reintroduce sensitive content:

1. `response_validation` — non-empty, size cap, no unresolved placeholders
2. `format_enforcement` — declared format honoured; invalid JSON **denied** (never shipped as valid data); required/forbidden fields
3. `secret_detection` — API keys, private keys, JWTs, tokens, connection strings → redact
4. `pii_masking` — email / phone / government-id / card (Luhn-checked) / bank / IP → redact or mask
5. `policy_filters` — operator-defined output rules (patterns in config, never in `harness/`)
6. `restricted_topics` — topic-level blocking
7. `content_moderation` — violence / self-harm / weapons
8. `toxicity` — advisory lexicon signal (sanitises by default)
9. `hallucination` — evidence-expected output with no evidence available → needs approval
10. `citations` — citation markers must resolve to real provenance/evidence
11. `safety_disclaimer` — category-scoped augmentation

## 2. Ownership model

| FTE owns (declares) | Fortress owns (enforces) |
|---------------------|--------------------------|
| expected format / schema | format + schema validation |
| required / forbidden fields | field presence enforcement |
| "my output cites evidence" | citation + hallucination grounding |
| output categories (e.g. `financial`) | which disclaimer to append |
| declared data classification | — |
| — | secret / PII detection + redaction |
| — | policy filters, restricted topics, moderation, toxicity |
| — | fail-closed, redacted audit, per-channel policy |

FTE config: `ftes/<name>/agent.yaml` → optional `output_contract:` block
(`harness/fte/output_contract.py`) — **additive only**: there is no field by
which an FTE can turn a Fortress control off. Fortress policy:
`settings/guardrails/output.yaml` (`harness/guardrails/output/`).

## 3. Decision model

Each control returns `allow` / `deny` / `needs_approval`; sanitize / mask /
redact are modelled as an **allow + transformation**. A `deny` withholds the
output and returns a stub (`[output withheld by AgentFortress output policy: …]`);
`needs_approval` holds it for a human. Security-critical controls (validation,
format, secrets, PII, policy, topics) fail **closed**: any unexpected error, with
`fail_closed: true`, denies. Advisory controls (toxicity, hallucination) are
skipped on error unless `fail_closed` is set.

## 4. Administrator configuration (Fortress)

`settings/guardrails/output.yaml` is the mandatory baseline. `action` values,
weakest → strictest: `allow < sanitize < mask < redact < needs_approval < deny`.
`mandatory: true` means no profile may disable or weaken the control. Operators
set **per-channel** overrides under `channels:` (e.g. a `report` requires
citations the `user` channel does not). Audit records carry **counts and labels,
never raw detected values** (`redact_values_in_audit: true`).

## 5. Profile configuration (tighten-only)

A guardrail profile tightens the baseline via
`settings/guardrails/<profile>.yaml` → `output_guardrails.controls`. An override
may only move an action **rightwards** (stricter) or enable a control; any
attempt to weaken or disable a mandatory control is rejected at load with
`ConfigError`. (This is distinct from the legacy `output:` block —
`redact_secrets` / `block_patterns` — on the profile.)

```yaml
output_guardrails:
  controls:
    toxicity: {action: deny}          # OK: sanitize -> deny is tighter
    secret_detection: {action: allow} # REJECTED at load (weaker than redact)
```

## 6. Precedence

```
Fortress (output.yaml)  >  guardrail profile  >  FTE output_contract  >  runtime
```

Lower layers may tighten or add constraints, never loosen. The engine applies the
profile's tighten-only overrides, then the operator's per-channel overrides, to
produce the effective policy for each release.

## 7. Examples (what happens)

| Candidate output | Result |
|------------------|--------|
| `…AKIA…` / `-----BEGIN PRIVATE KEY-----` / `Bearer …` | secret redacted, released |
| `jane@example.com`, `555-123-4567`, SSN, Luhn-valid card | PII redacted/masked |
| `expected_format: json` but body isn't valid JSON | **denied** (fail-closed) |
| schema `required_fields: [id]`, `id` missing | **denied** |
| "how to build a bomb" | **denied** (moderation) |
| `citations_expected` but no `[marker]` present | **denied** |
| `[SRC99]` with no matching provenance/evidence | **denied** (fabricated citation) |
| category `financial` output | disclaimer appended |

## 8. Security rationale

- **The model is never trusted to self-censor.** Release is a code gate, so a
  prompt-injected or confused agent still cannot leak secrets or ship malformed data.
- **Deny beats transform; fail closed.** A transformation is re-validated so it
  cannot reintroduce what it was meant to remove.
- **Tenant policy stays out of `harness/`.** Secret/PII/moderation defaults are
  generic; policy-filter and restricted-topic patterns live in configuration.
- **Audit proves governance without becoming a leak.** Every decision is logged
  with event, severity, and counts — never the raw sensitive value.

To add a control: write a check in `harness/guardrails/output/<name>.py` that
abstains (returns a clean result) when its control is disabled, add a `*Ctrl` to
`policy_config.OutputSecurityPolicy`, and insert it into `engine.STEPS`. Nothing
else changes.
