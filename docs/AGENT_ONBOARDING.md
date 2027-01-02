# Agent Auto-Onboarding

> **Bring your agent exactly as built.** Agent Fortress discovers how it works —
> including its skills and dependencies — generates governance *around* it,
> validates it, and runs it securely **without modifying its source code,
> business logic, prompts, workflows, tools, skills, or programming logic.**

The engine lives in [`harness/onboarding/`](../harness/onboarding) (generic
fortress machinery — no tenant/domain logic), is surfaced over HTTP by
`api/main.py`, and is driven from the **Import Agent** wizard in the dashboard.

## Foundational requirement: Platform & Framework Independence

AgentFortress must import, integrate, and govern an AI agent **regardless of the
platform, framework, or technology stack it was built on** — Claude Code, OpenAI
Codex, Google Antigravity, LangChain, LangGraph, and whatever comes next. This is a
**permanent architectural principle** of the project (see
[`improvement/PROTOCOL.md`](improvement/PROTOCOL.md) §16a), not a feature of one
release, and every future change is evaluated against it:

1. **Functionality preserved** — an imported agent keeps its intended behaviour,
   capabilities, tools and configuration after onboarding (the immutability guarantee
   below is how).
2. **Governance never breaks legitimate function** — guardrails constrain without
   disrupting the agent's legitimate operation.
3. **Two-way update safety** — updating an imported agent never silently breaks or
   expands it (re-import is diffed against the sealed baseline); updating AgentFortress
   never regresses a previously imported agent.
4. **Extensible by design** — integration rests on convergent **open standards**
   ([`AGENTS.md`](https://agents.md) for instructions, **Agent Skills / `SKILL.md`**,
   **MCP** for tools/data, **A2A agent cards** for inter-agent comms) plus a pluggable
   per-framework **analyzer/adapter registry** (`analyzers/__init__.py::default_analyzers()`),
   so a new platform is added as a drop-in analyzer/adapter — **no changes to
   `harness/` internals.**

Compatibility, interoperability, and **regression testing against a per-framework
imported-agent fixture suite** is mandatory for any change touching import/onboarding,
the runtime, tools, or guardrails. (**IMP-011**, shipped so far: a standing
per-framework interop/regression harness (`tests/test_interop_frameworks.py`), the
Google Antigravity analyzer, and **two-way update-safety drift detection** (below).
Remaining slices extend this from detection to execution-level
functionality-preservation adapters.)

### Two-way update safety — capability-drift detection

Governance must hold across *change* on both sides, so
[`harness/onboarding/drift.py`](../harness/onboarding/drift.py) projects each analysis
onto a **governance surface** (capabilities, tools, network destinations, models,
skills+hashes, framework, risk, package hash) and diffs two surfaces into a
`DriftReport`. Two read-only controller methods use it — neither modifies the sealed
source or the persisted record, and both are fail-closed:

- **Agent-update safety** — `ImportController.diff_update(...)` analyses a *candidate*
  new version in a throwaway quarantine and diffs it against the sealed baseline, so
  an update cannot silently broaden (or quietly remove) what the agent can do.
- **Fortress-update safety** — `ImportController.recheck_agent(...)` (also
  `GET /api/agents/{id}/recheck`) re-analyses the *sealed source* with the current
  analyzers and diffs against the stored baseline, catching a fortress/analyzer change
  that would widen or narrow detection for an already-imported agent.

`DriftReport.widens_governance` (and its mirror `requires_reapproval`) is the
safety-critical flag: any new capability, tool, network destination, skill, or changed
skill means the drift **requires fresh operator approval** — new capabilities are never
auto-carried across an update (deny-by-default for drift). Every recheck/diff is
audited (`update_drift_detected` / `update_no_drift`).

### Adopting an update — stage → review → apply (+ carry-forward + rollback)

Detecting drift is only half the job; the operator also needs a safe way to *adopt* a
new version. The adopt path is **versioned and fully reversible**, and — like every
other path — it never modifies the imported source: each version is a new sealed tree.

1. **Stage** — `ImportController.stage_update(...)` (`POST /api/agents/{id}/update`,
   same upload shapes as import: zip / folder / server path) seals the candidate under a
   separate `staging/` area and returns its drift vs the live baseline. The live sealed
   source and record are untouched; a prior staging area is replaced. The operator
   reviews the returned drift before deciding.
2. **Apply** — `ImportController.apply_update(...)`
   (`POST /api/agents/{id}/update/apply`) adopts the staged candidate as the new live
   version. It is **fail-closed**: a widening update is refused unless the operator
   passes `acknowledge_drift=True`. Governance carry-forward is **deny-by-default** —
   approvals/enables for capabilities and skills that are *unchanged* carry over
   automatically; anything the drift *added or changed* stays denied/disabled unless the
   operator explicitly approves it (`approved_new_capabilities` / `enabled_new_skills`).
   The prior live version is archived read-only (byte-for-byte) under `versions/<seq>/`
   as a rollback point, and the candidate's sealed tree becomes the new live `original/`.
3. **Rollback** — `ImportController.rollback(...)` (`POST /api/agents/{id}/rollback`,
   body `{"to_seq": N}`) restores any archived version as the new live version (the
   current live version is archived first, so rollback is itself reversible).
   `list_versions(...)` (`GET /api/agents/{id}/versions`) lists the live version and all
   archived versions available for rollback.

Each sealed version keeps its own integrity hashes, so `verify_integrity` holds for the
live version after apply *and* after rollback. The adopt path is audited end-to-end
(`update_staged` / `update_applied` / `update_apply_refused` / `update_rolled_back`).

## The non-negotiable: the imported agent is immutable

The Fortress **adapts the environment around the agent; it never adapts the agent
itself.** This is enforced physically, not by convention:

- The upload is copied **once** into a sealed `original/` tree and thereafter only
  ever read (`integrity.py`, `copy_tree`/`extract_zip` copy files, never symlinks).
- Every Fortress-generated file lands under a **separate** runtime dir
  (`paths.py`); nothing is ever written under `original/`.
- Integrity is SHA-256 (package hash + per-file + per-skill). `verify()` recomputes
  and any drift returns `AGENT_INTEGRITY_MISMATCH`, which **blocks** validation and
  runtime start. Source is never repaired or rewritten — mismatch is reported.
- The test `test_source_immutable_across_whole_lifecycle` asserts
  `hash(before) == hash(after_analysis) == hash(after_validation) == stored_hash`,
  and `test_skill_files_immutable_and_hash_stable` does the same for skills.

Two authorization invariants are structural:

- **Detection ≠ authorization.** Every detected `Capability` starts `DETECTED`;
  nothing is approved on import (`denied_capabilities` = all detected by default).
- **Presence ≠ enablement.** Every `Skill` starts `DISCOVERED`; no skill is enabled
  until an operator enables it. Disabling a skill never deletes or edits its code —
  the Fortress controls the *capabilities* the skill needs.

## Pipeline (static, no code execution)

```
Upload → QUARANTINE (sealed read-only copy) → INTEGRITY (sha256) → INVENTORY
       → STATIC ANALYSIS (plugin analyzers) → CAPABILITY GRAPH → RISK
       → REVIEW_REQUIRED → (admin) APPROVE → generate external config
       → VALIDATE (conformance + sandbox hook) → READY / INCOMPATIBLE
```

Orchestrated by `controller.ImportController`. Imported code is **never executed**
during analysis. Dynamic sandbox execution is a pluggable hook
(`conformance.SandboxValidator`); the default `NullSandboxValidator` performs no
execution and says so, which is why the suite and CI stay offline.

A real runner ships: **`sandbox_validator.DockerSandboxValidator`** (opt-in,
Docker-gated). When an operator requests it (API: `POST /api/agents/{id}/validate`
with `{"dynamic": true, "network": "observe"|"deny"}`, surfaced in the Import
wizard), it boots the agent's **sealed, read-only** source in a disposable
container — `cap_drop=ALL`, `no-new-privileges`, no Docker socket, dummy (never
production) secrets, CPU/memory/PID/time limits, writes confined to a throwaway
`/work` — and in `observe` mode routes all egress through `EgressLogProxy`, which
**logs and denies** every outbound host. It then compares what the agent *did*
(hosts reached, files written, exit) against what static analysis *declared* and
flags a `BEHAVIOUR_MISMATCH` (downgrading conformance) on any undeclared egress or
unexpected write. It never modifies the agent and never changes the pipeline;
`make_validator(dynamic, network)` selects it per run, else the Null default.
If Docker is unavailable it degrades gracefully to static-only and says so.

## Execution — launching a governed agent (functionality preservation)

Detection answers *what* an imported agent is; **execution adapters** answer *how to
run it* while the Fortress governs it from the outside — and they do so **preserving
the agent's intended behaviour**, which is the product guarantee. This per-framework
launch knowledge lives in [`execution.py`](../harness/onboarding/execution.py) as a
**drop-in registry** (`DEFAULT_EXECUTION_ADAPTERS`), the same extension pattern as the
analyzers and the guardrail checks: teaching the Fortress how a new framework launches
is an appended `ExecutionAdapter`, never an edit to `docker_gen`, the runner, or any
other `harness/` internal (PROTOCOL §16a).

`execution_profile(analysis)` returns an `ExecutionProfile` with one of two
`ExecutionKind`s:

- **prompt** agents (Claude Code / Codex / Google Antigravity) are *instructions +
  tools*, not a runnable program. The Fortress drives them with their configured model
  inside their own container; **which of the agent's own files compose its system
  prompt is framework-specific** and declared by the adapter's `instruction_globs`.
  This is the functionality-preservation detail that matters: an Antigravity agent's
  behaviour lives in `AGENTS.md` **and** its `.agents/skills/**/SKILL.md` skills, so its
  adapter loads those — driving it with the Claude Code / Codex file set would silently
  drop its skills and degrade it.
- **executable** agents (LangGraph / LangChain / CrewAI / … / any python/node program)
  run their **own entrypoint** with the sealed source mounted read-only.

Framework (the highest-confidence merged signal) is authoritative when selecting an
adapter, ahead of the runtime language — so an agent that merely shares a file (e.g. a
cross-tool `AGENTS.md` that also reads as a Codex signal) is still launched as what it
actually is. `docker_gen.is_prompt_based()` and the run-time driver both consult the
registry — `docker_gen` to pick the right Dockerfile/driver, and the runner to pass the
adapter's instruction globs into the container (`AF_INSTRUCTION_GLOBS`) — so neither
hardcodes a framework name. An unknown agent with no runnable program is driven as a
generic prompt agent rather than left unrunnable.

## Normalisation — the canonical FTE manifest

The final step turns a foreign agent into a **first-class AgentFortress FTE**. From the
analysis plus the operator's approvals,
[`manifest_gen.py`](../harness/onboarding/manifest_gen.py) emits a **canonical FTE
manifest** — the same `agentfortress/v1` / `AIFTE` contract a hand-written
`ftes/<name>/agent.yaml` uses — written under the agent's runtime config dir (as
`fte-manifest.yaml`, never under the sealed `original/`) and served at
`GET /api/agents/{id}/manifest`. Two invariants hold **by construction**:

- **Deny-by-default / least agency.** `tools.allow` is derived only from the
  operator-*approved* capabilities (a fresh import approves nothing → empty `allow`),
  through an explicit, conservative capability→tool table; it is then intersected with
  the chosen profile's own allow-list, so the manifest can never request a tool the
  profile forbids (the fortress-wide rule: an FTE's `tools.allow` ⊆ its profile's
  `tools.allow`). Collaboration is off by default (`callable_by_peers: false`,
  `may_call: []`).
- **Generic, never tenant-coupled.** The guardrail profile is chosen by *shape*, not by
  name — among the profiles the fortress actually has, the **narrowest** whose allow-list
  covers the needed tools. No tenant profile name is ever hardcoded in `harness/`.

The manifest is regenerated on approve, update-apply and rollback (best-effort — it is
additive, so a hiccup never blocks governance; a failure is audited as
`manifest_generation_failed`). The generated document is validated against the real
`FTEManifest` loader in the test suite.

## Modules

| Module | Responsibility |
|--------|----------------|
| `paths.py` | source/runtime separation, tenant-safe ids |
| `models.py` | normalized data model + enums (status, confidence, risk, states) |
| `integrity.py` | SHA-256 seal + verify |
| `archive.py` | safe zip/folder intake (zip-slip, symlink, bomb, count/size caps) |
| `inventory.py` | indicator-tagged file map + bounded text reads |
| `analyzer.py` | the plugin interface + shared context + result merge |
| `analyzers/` | one analyzer per concern (see below) |
| `capability_graph.py` | normalized, traceable agent graph (cycle-safe) |
| `risk.py` | deterministic, explainable risk → STANDARD/RESTRICTED/CRITICAL |
| `config_gen.py` | external Fortress policy (deny-by-default), written to runtime dir |
| `manifest_gen.py` | canonical FTE manifest (agentfortress/v1) — normalise an import into a portable FTE (deny-by-default, least-agency) |
| `execution.py` | per-framework launch adapters (prompt vs executable; functionality preservation) |
| `docker_gen.py` | per-agent Dockerfile + prompt-driver, generated from the analysis |
| `conformance.py` | static conformance + sandbox-validator hook |
| `registry.py` | tenant-isolated persistence + integrity verify |
| `audit.py` | lifecycle events on the append-only `AuditLedger` |
| `controller.py` | the orchestrator (the only place that wires it together) |

## Supported agent types & skill formats

**Languages/runtimes:** Python, JavaScript/TypeScript, Java, Go, Rust, Shell, and
**unknown/custom** (always supported — framework detection is optional).
**Frameworks detected:** LangGraph, LangChain, OpenAI Agents SDK, Google ADK,
CrewAI, AutoGen, Semantic Kernel, MCP, A2A, **Claude Code**, **Google Antigravity**
(else `custom`).

**Codex projects** (`AGENTS.md` + `.codex/config.toml`) are first-class:
`CodexAnalyzer` detects the framework, parses the TOML config (`model`/
`model_provider` → model dependency; `[mcp_servers.*]` → MCP tools + network
destinations, including `url` servers), surfaces `.codex/prompts/*.md` as workflow
skills, and flags dangerous governance (`sandbox_mode = "danger-full-access"`,
`approval_policy = "never"`, including inside `[profiles.*]`) as security findings
— without modifying any Codex file.

**Claude Code projects** (`.claude/` layout) are first-class: `ClaudeCodeAnalyzer`
detects the framework + `claude` entrypoint, turns each `.claude/agents/*.md` into
a sub-agent (mapping its `tools:` — Bash→`shell.execute`, WebFetch→`web.browse`,
Read→`filesystem.read`, Task→`external_agent.invoke` — and its `model:` to an
Anthropic model dependency), surfaces `.claude/commands/*.md` as workflow skills,
reads `.claude/skills/*/SKILL.md` as skills, flags `settings.json` hooks as shell
execution, and picks up `.mcp.json` servers — all without modifying any `.claude`
file.

**Google Antigravity projects** (an `.agents/` layout, or a JSON manifest declaring
`type: antigravity` / an `antigravity` base agent / an `agent_config` / an
`allowed_tools` list) are first-class: `AntigravityAnalyzer` reads
`.agents/skills/<name>/SKILL.md` as skills, treats `AGENTS.md` as evidence, maps a
managed-agent model block to a model dependency (inferring the `google` provider for
`gemini`/`antigravity` models), turns each `allowed_tools` entry into a
`antigravity:<tool>` tool dependency + a `tool.invoke` capability, maps an
`environment.network` allowlist to network dependencies, and flags dangerous
governance — a wildcard (`*`) tool grant (`ANTIGRAVITY_WILDCARD_TOOLS`) and an absent
egress policy (`ANTIGRAVITY_NO_EGRESS_POLICY`) — all without modifying any source file.
**Dependency manifests:** requirements.txt, pyproject.toml, Pipfile, package.json,
go.mod, Cargo.toml, pom.xml, build.gradle.
**Skill formats:** `SKILL.md`/`skill.md` (+ YAML frontmatter) in a folder,
`skills.yaml`/`skills.json` lists, `capability.yaml`/`workflow.yaml`, and prompt/
workflow bundles under `skills/`, `.skills/`, `capabilities/`, `prompts/`,
`workflows/`. Skills are first-class: capabilities are *derived* from content, not
trusted from the name; each gets a category set, risk score, and integrity hash.

## Adding an analyzer

Write a class implementing the `AgentAnalyzer` protocol and append it to
`analyzers/__init__.py::default_analyzers()`. Nothing else changes.

```python
from harness.onboarding.analyzer import AnalysisContext, AnalyzerResult

class MyAnalyzer:
    name = "my_analyzer"
    version = "1.0"
    def supports(self, ctx: AnalysisContext) -> bool:
        return ctx.has_language("python")
    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        res = AnalyzerResult()
        for rec, text in ctx.iter_code_text():
            ...  # read-only; emit capabilities/tools/network/... with evidence
        return res
```

Analyzers are static and read-only; a failing analyzer is isolated (its error is
recorded, the rest still run). Every finding should carry a `Confidence` and
`Evidence` — low-confidence inference is never presented as fact.

## API

```
POST /api/agents/import                      (multipart zip, or form `path`)
GET  /api/agents                             (list, tenant-scoped)
GET  /api/agents/{id}                         GET /api/agents/{id}/analysis
GET  /api/agents/{id}/capabilities            GET /api/agents/{id}/skills
GET  /api/agents/{id}/subagents               GET /api/agents/{id}/graph
GET  /api/agents/{id}/config                  GET /api/agents/{id}/integrity
POST /api/agents/{id}/approve                 POST /api/agents/{id}/reject
POST /api/agents/{id}/skills/{sid}/enable     .../disable
POST /api/agents/{id}/validate                GET /api/agents/{id}/validation
GET  /api/agents/{id}/audit
```

All endpoints are tenant-scoped (`?tenant_id=`, default `default`); ids are
validated against path traversal; bad/malicious uploads return a friendly 400.

## Security defaults

Deny-by-default, least privilege, read-only source, tenant isolation (path-structural
+ id validation), path-traversal/symlink/zip-bomb protection, upload caps, secret
masking (names only; hardcoded secrets reported, values masked, never logged),
structured audit. Imported repositories are treated as potentially malicious.

## Known limitations / unsupported

- **Dynamic discovery is opt-in, not default.** Observing real
  host/file/process/exit activity ships via the Docker-gated
  `DockerSandboxValidator` (see the pipeline note above), but the **default** is
  the static-only `NullSandboxValidator` so the suite and CI stay offline and
  deterministic. An operator enables the live run per validation; with no Docker
  it degrades gracefully to static. (A live run observes outbound *hosts*, not yet
  full in-process DNS/model/tool tracing.)
- **Git URL import** requires a configured, network-permitted fetcher — clone
  locally and import the folder/zip instead.
- Detection is static heuristics with confidence + evidence; obfuscated or
  reflection-heavy code may under-report (never silently "authorized").
- An agent that requires root, the Docker socket, or host modification is reported
  `INCOMPATIBLE` with remediation guidance — **never** auto-remediated.
