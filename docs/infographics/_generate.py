"""Infographic generator for AgentFortress phases.

Dependency-free: emits a self-contained SVG (no matplotlib, no network) so the
Definition-of-Done infographic can be regenerated on any machine. Each phase
calls :func:`render_infographic` with its title and a few labelled card sections.

Usage:
    python docs/infographics/_generate.py          # regenerate all known phases
    python docs/infographics/_generate.py phase0    # regenerate one
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# --- palette (works on light or dark backgrounds; the panel paints its own bg) ---
BG = "#0f172a"  # slate-900
PANEL = "#1e293b"  # slate-800
CARD = "#334155"  # slate-700
ACCENT = "#38bdf8"  # sky-400
ACCENT2 = "#a78bfa"  # violet-400
TEXT = "#e2e8f0"  # slate-200
MUTED = "#94a3b8"  # slate-400
GOOD = "#4ade80"  # green-400

WIDTH = 1000


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_infographic(
    slug: str,
    title: str,
    subtitle: str,
    sections: list[tuple[str, list[str]]],
    *,
    footer: str = "",
) -> Path:
    """Render a phase infographic to docs/infographics/<slug>.svg and return the path."""
    # Layout maths: header block, then a stack of cards sized to their content.
    pad = 32
    header_h = 128
    card_title_h = 40
    line_h = 26
    card_gap = 20
    inner_pad = 20

    cards: list[str] = []
    y = header_h + pad
    for heading, items in sections:
        body_h = card_title_h + len(items) * line_h + inner_pad
        cards.append(_card(pad, y, WIDTH - 2 * pad, body_h, heading, items))
        y += body_h + card_gap

    total_h = y + (40 if footer else 0) + pad - card_gap

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{total_h}" '
        f'viewBox="0 0 {WIDTH} {total_h}" font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
        f'<rect width="{WIDTH}" height="{total_h}" rx="18" fill="{BG}"/>',
        # header
        f'<rect x="{pad}" y="{pad}" width="{WIDTH - 2 * pad}" height="{header_h - pad}" '
        f'rx="12" fill="{PANEL}"/>',
        f'<text x="{pad + 24}" y="{pad + 40}" font-size="30" font-weight="700" fill="{TEXT}">'
        f"\U0001f3f0 {_esc(title)}</text>",
        f'<text x="{pad + 24}" y="{pad + 70}" font-size="16" fill="{MUTED}">{_esc(subtitle)}</text>',
    ]
    parts.extend(cards)
    if footer:
        parts.append(
            f'<text x="{pad}" y="{total_h - 24}" font-size="14" fill="{GOOD}">{_esc(footer)}</text>'
        )
    parts.append("</svg>")

    out = HERE / f"{slug}.svg"
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def _card(x: int, y: int, w: int, h: int, heading: str, items: list[str]) -> str:
    line_h = 26
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{PANEL}"/>',
        f'<rect x="{x}" y="{y}" width="6" height="{h}" rx="3" fill="{ACCENT}"/>',
        f'<text x="{x + 24}" y="{y + 30}" font-size="19" font-weight="700" fill="{ACCENT}">'
        f"{_esc(heading)}</text>",
    ]
    ty = y + 30 + 30
    for item in items:
        parts.append(
            f'<circle cx="{x + 30}" cy="{ty - 5}" r="3" fill="{ACCENT2}"/>'
            f'<text x="{x + 44}" y="{ty}" font-size="15" fill="{TEXT}">{_esc(item)}</text>'
        )
        ty += line_h
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# Phase registry
# --------------------------------------------------------------------------- #


def phase0() -> Path:
    return render_infographic(
        slug="phase0_scaffold",
        title="Phase 0 - Scaffold",
        subtitle="The fortress skeleton: layout, settings loaders, backend catalog, CLI, Docker.",
        sections=[
            (
                "Repository layout",
                [
                    "settings/  - operator-editable YAML (harness, guardrail profiles, matrix)",
                    "harness/   - the generic fortress (6 components + guardrails + fte + a2a)",
                    "ftes/      - portable, drop-in agent folders (_template + pentest crew)",
                    "api/ web/  - FastAPI + React (built in Phase 10)",
                    "docs/ tests/ - roadmap, infographics, pytest suite",
                ],
            ),
            (
                "Settings loaders (Pydantic, fail-loud & fail-closed)",
                [
                    "harness.yaml       -> HarnessSettings (fortress, backends, loop, observ.)",
                    "guardrails/*.yaml  -> profile discovery (default, read-only, pentest-active)",
                    "interaction_matrix -> who may delegate to whom (default DENY)",
                    "cross-references validated on load (e.g. default profile must exist)",
                ],
            ),
            (
                "Backend catalog (one OpenAI-SDK path for all)",
                [
                    "ollama - self-hosted, keyless",
                    "openai - key via OPENAI_API_KEY",
                    "kimi   - Moonshot, key via KIMI_API_KEY",
                    "secrets read from env by NAME only; never stored in settings",
                ],
            ),
            (
                "CLI + Docker",
                [
                    "agentfortress backends | list | configure | chat",
                    "configure = a config 'doctor' that validates the whole bundle",
                    "Dockerfile (control-plane) + docker-compose.yml (control + api)",
                    "control-plane image is SEPARATE from the sandbox image (Phase 5)",
                ],
            ),
        ],
        footer="Definition of Done: 17 tests pass - ruff clean - black clean - offline, no keys.",
    )


def phase1() -> Path:
    return render_infographic(
        slug="phase1_loop",
        title="Phase 1 - Component 1: Loop",
        subtitle="Turning a stateless model into a stateful agent (bare loop) + the FTE runtime.",
        sections=[
            (
                "Provider-agnostic LLM client (one path for all)",
                [
                    "LLMClient protocol: chat(messages) -> LLMResponse",
                    "OpenAICompatibleClient serves OpenAI / Kimi / Ollama alike",
                    "ScriptedLLMClient: deterministic, offline, records every call",
                    "fails closed when a required API key is missing (no network hit)",
                ],
            ),
            (
                "AI FTE runtime (portable folders -> typed objects)",
                [
                    "manifest.py: full agent.yaml schema (brief 6.2), apiVersion/kind gate",
                    "registry.py: discover ftes/, validate profile + backend, unique roles",
                    "state.py: per-FTE backend choice persisted OUTSIDE the portable folder",
                    "resolve_backend: persisted wizard choice wins over the suggestion",
                ],
            ),
            (
                "The bare stateful loop",
                [
                    "system message = injected intent + system_prompt.md (+ static files)",
                    "every turn replays the FULL history -> the agent is stateful",
                    "step budget caps model calls per session (LLM10, bounded consumption)",
                    "Phase 2 rebuilds this as ReAct think->act->observe with tools",
                ],
            ),
            (
                "CLI (Typer + Rich)",
                [
                    "setup <fte> - backend wizard, persists to .harness/fte_state/",
                    "chat <fte>  - interactive stateful session (requires setup first)",
                    "list        - now registry-backed: shows resolved backend per FTE",
                ],
            ),
        ],
        footer="Definition of Done: 37 tests pass - ruff clean - black clean - full history replay proven offline.",
    )


def phase2() -> Path:
    return render_infographic(
        slug="phase2_tools",
        title="Phase 2 - Component 2: Tools",
        subtitle="Self-describing tools + the ReAct loop (think -> act -> observe).",
        sections=[
            (
                "The @tool registry (auto-schema from code)",
                [
                    "@tool derives name/description/params from the function signature",
                    "docstring first line -> description; type hints -> JSON schema types",
                    "ToolResult is uniform (ok/content/error) - tools never crash the loop",
                    "per-tool argument validation: required present, no unknown args",
                ],
            ),
            (
                "Core tools (scoped + safe)",
                [
                    "read / write / list - confined to the FTE workspace (path-escape refused)",
                    "bash - PLACEHOLDER; real shell only in the sandbox (Phase 5)",
                    "http_get / dns_lookup - network, egress-gated from Phase 5",
                    "FTE-specific tools layer on top of the global registry",
                ],
            ),
            (
                "ReAct loop: think -> act -> observe",
                [
                    "text protocol (ACTION: / FINAL:) works across OpenAI/Kimi/Ollama",
                    "model calls a tool, observes the structured result, repeats",
                    "step budget caps reasoning steps (LLM10, unbounded consumption)",
                    "graceful parse fallback: no markers -> treat reply as the answer",
                ],
            ),
            (
                "Per-FTE tool grants (least agency)",
                [
                    "every call passes a gate BEFORE it runs",
                    "denied tool never executes; the model is told why",
                    "Phase 2 gate = manifest allow-list; Phase 3 swaps in the engine",
                    "CLI: `agentfortress tools` lists the registered core tools",
                ],
            ),
        ],
        footer="Definition of Done: 49 tests pass - ruff clean - black clean - denied tool proven not to run.",
    )


def phase3() -> Path:
    return render_infographic(
        slug="phase3_guardrails",
        title="Phase 3 - Guardrail engine",
        subtitle="The walls: one engine evaluates every action against a declarative profile.",
        sections=[
            (
                "The profile (declarative YAML, fully enforced)",
                [
                    "10 blocks map to OWASP control families (input/tools/execution/...)",
                    "safe defaults: a minimal profile still validates",
                    "shipped: default (strict), read-only, pentest-active",
                    "an FTE names a profile; the engine enforces it in CODE",
                ],
            ),
            (
                "engine.evaluate(action, profile) -> Decision",
                [
                    "Decision = allow | deny | needs_approval, with control + reason",
                    "aggregates independent check modules (one per control family)",
                    "Phase 3 checks: tools (ASI02), resources (LLM10)",
                    "deny-list ALWAYS beats allow-list",
                ],
            ),
            (
                "The three laws",
                [
                    "least agency: the FTE must be granted the tool (manifest allow-list)",
                    "fail-closed: any check error or no vouch -> DENY",
                    "auditable: every decision appended to the immutable ledger",
                    "SessionGuard.gate wires the engine into the ReAct loop",
                ],
            ),
            (
                "Proven by tests",
                [
                    "a denied tool NEVER executes (no side effects)",
                    "the denial is written to .harness/audit/ledger.jsonl",
                    "per-turn tool-call cap enforced",
                    "harness.runtime.build_agent = FTE + tools + guard + loop",
                ],
            ),
        ],
        footer="Definition of Done: 58 tests pass - ruff clean - black clean - denied tool proven not to run + audited.",
    )


def phase4() -> Path:
    return render_infographic(
        slug="phase4_context",
        title="Phase 4 - Component 3: Context",
        subtitle="What the model sees each call - layered, budgeted, and sanitised.",
        sections=[
            (
                "The context builder (layered)",
                [
                    "1 identity + intent   2 system prompt (four jobs)",
                    "3 static context (policies / ROE)   4 retrieved knowledge (Phase 6)",
                    "5 tool docs + protocol (appended by the loop)",
                    "build_system_content() is the single canonical assembler",
                ],
            ),
            (
                "History strategy (pluggable)",
                [
                    "FullHistory - send everything (faithful, unbounded)",
                    "WindowedHistory - system + most recent N turns",
                    "CompactingHistory - collapse the middle into a summary",
                    "the loop keeps full memory; the strategy decides what to send",
                ],
            ),
            (
                "Untrusted-content sanitisation (ASI01 / LLM01)",
                [
                    "tool output / RAG / A2A messages are UNTRUSTED by default",
                    "injection patterns detected and redacted line-by-line (no silent edits)",
                    "profile.input.strip_untrusted_instructions drives it",
                    "input_check denies over-max_chars input (LLM10)",
                ],
            ),
            (
                "Wired into the runtime",
                [
                    "ReActAgent gained a ContextBuilder + observation_filter",
                    "build_agent sanitises observations per the FTE's profile",
                    "e2e: a poisoned file is read back REDACTED, never as an override",
                    "legitimate content always preserved",
                ],
            ),
        ],
        footer="Definition of Done: 66 tests pass - ruff clean - black clean - injection neutralised in the loop.",
    )


def phase5() -> Path:
    return render_infographic(
        slug="phase5_environment",
        title="Phase 5 - Component 4: Environment",
        subtitle="The disposable sandbox + the Scope Authorization Gate.",
        sections=[
            (
                "The sandbox (untrusted code runs ONLY here)",
                [
                    "DockerSandboxRunner: disposable container, bind-mounted /work,",
                    "  no ambient network, labelled for orphan cleanup, non-root",
                    "LocalSandboxRunner: DEV/TEST fallback (never used implicitly)",
                    "separate sandbox image (Dockerfile.sandbox) from the control plane",
                ],
            ),
            (
                "Execution guardrails (ASI05)",
                [
                    "shell allow/deny enforced in CODE before any command runs",
                    "deny-list wins; allow-list gates the rest",
                    "sandbox_required: no sandbox attached -> execution refused",
                    "bash tool runs only through a bound sandbox",
                ],
            ),
            (
                "Scope Authorization Gate (ASI09)",
                [
                    "nothing active runs until a human authorises the target scope",
                    "ScopeStore records who/when/what, persisted to .harness/scopes.json",
                    "autonomy_check returns needs_approval for gated actions",
                    "CLI: agentfortress scope authorize|list|revoke",
                ],
            ),
            (
                "Proven by tests",
                [
                    "deny-listed shell command blocked in the loop (never executed)",
                    "allow-listed command runs and returns output",
                    "bash refused when no sandbox is attached",
                    "scope store round-trip; approval gate flips to allow once granted",
                ],
            ),
        ],
        footer="Definition of Done: 77 tests pass - ruff clean - black clean - shell walls enforced in code.",
    )


def phase6() -> Path:
    return render_infographic(
        slug="phase6_memory",
        title="Phase 6 - Component 5: Memory",
        subtitle="Short-term session + long-term findings/RAG, with source validation.",
        sections=[
            (
                "Long-term memory (harness-owned writes)",
                [
                    "FindingsStore: append-only JSONL of structured findings per engagement",
                    "writes go through the MemoryManager, never directly from the model",
                    "remember() = agent synthesis (trusted); sanitised for injection",
                    "consolidate() = end-of-session write trigger",
                ],
            ),
            (
                "RAG (embedded vector store)",
                [
                    "dependency-free hashing embedding + cosine (swappable)",
                    "each entry carries source + trusted flag",
                    "recall() retrieves TRUSTED knowledge only by default",
                ],
            ),
            (
                "Source validation (ASI06 - memory poisoning)",
                [
                    "untrusted content (web/A2A) is quarantined: indexed, not retrievable",
                    "refused outright when validate_sources and no quarantine allowed",
                    "memory_check guardrail enforces the policy on every write",
                    "web_search ingests results as UNTRUSTED by design",
                ],
            ),
            (
                "Wired into the runtime",
                [
                    "build_agent auto-provisions memory when the FTE declares long_term",
                    "recall / remember / web_search tools operate via ctx.extras",
                    "e2e: remember -> recall surfaces it; web results quarantined",
                ],
            ),
        ],
        footer="Definition of Done: 85 tests pass - ruff clean - black clean - untrusted memory quarantined.",
    )


def phase7() -> Path:
    return render_infographic(
        slug="phase7_a2a",
        title="Phase 7 - A2A collaboration",
        subtitle="Agents ask peers for help - but the fortress decides who may talk to whom.",
        sections=[
            (
                "Agent Cards (discovery)",
                [
                    "each FTE advertises role, icon, intent, skills, callable?",
                    "analogous to /.well-known/agent-card.json",
                    "the broker uses cards to describe & decide delegation",
                ],
            ),
            (
                "The delegate(role, task) tool",
                [
                    "hands a sub-task to a peer and returns its result into context",
                    "runs the callee at depth+1, inheriting caller scope",
                    "operates via ctx.extras -> tools stay independent of a2a",
                ],
            ),
            (
                "The broker = the gatehouse (ASI07 / ASI08)",
                [
                    "interaction matrix enforced (default DENY) - fortress decision",
                    "callable_by_peers flag respected",
                    "delegation-depth cap prevents cascading loops",
                    "messages HMAC-signed with the fortress key + size-bounded",
                ],
            ),
            (
                "Proven by tests",
                [
                    "Recon -> Scanner allowed (matrix); result flows back",
                    "Reporter -> anyone refused (default deny)",
                    "non-callable peer + depth cap both refuse",
                    "every delegation audit-logged",
                ],
            ),
        ],
        footer="Definition of Done: 94 tests pass - ruff clean - black clean - matrix + depth cap + signed messages.",
    )


def phase8() -> Path:
    return render_infographic(
        slug="phase8_observability",
        title="Phase 8 - Component 6: Observability + Audit",
        subtitle="Every model call, tool call, and decision is logged, traced, metered.",
        sections=[
            (
                "Traces (span per unit of work)",
                [
                    "one trace-id per session; a span for each model/tool call",
                    "duration + attributes captured; persisted to the trace dir",
                    "replay exactly what an agent did and how long it took",
                ],
            ),
            (
                "Metrics (LLM10 visibility)",
                [
                    "model calls, tool calls, tools denied",
                    "tokens in/out, total latency, estimated cost (price table)",
                    "per-tool call counts",
                ],
            ),
            (
                "Immutable audit ledger",
                [
                    "append-only JSONL: guardrail decisions, model/tool calls, A2A",
                    "ObservedLLM wraps any client; SessionObserver records + logs",
                    "CLI: agentfortress audit -n 20",
                ],
            ),
            (
                "Evals harness (red-team checks)",
                [
                    "run_evals(cases) -> pass/fail with detail",
                    "built-ins: denied tool blocked, injection neutralised, deny>allow",
                    "CLI: agentfortress evals (exits non-zero on any failure)",
                ],
            ),
        ],
        footer="Definition of Done: 100 tests pass - ruff clean - black clean - full session traced + audited.",
    )


def phase9() -> Path:
    return render_infographic(
        slug="phase9_pentest_crew",
        title="Phase 9 - The pentest crew (first tenant)",
        subtitle="Six portable FTEs the GENERIC harness runs unchanged.",
        sections=[
            (
                "The crew (authorized methodology)",
                [
                    "🎖 Pentest Lead  - plan + delegate (read-only)",
                    "🐰 Recon        - passive OSINT/DNS (read-only)",
                    "🔍 Scanner      - active port/service scan (pentest-active)",
                    "🧩 Enumerator   - service/tech fingerprint (pentest-active)",
                    "🧪 Vuln Analyst - CVE mapping / risk (read-only)",
                    "📝 Reporter     - CISO-grade report (read-only)",
                ],
            ),
            (
                "Least agency per role",
                [
                    "each FTE granted only the tools its stage needs",
                    "active roles (Scanner/Enumerator) use the sandbox + pentest-active",
                    "analysis/report roles stay read-only",
                    "every grant is a subset of its profile's allow-list",
                ],
            ),
            (
                "Wired to the interaction matrix",
                [
                    "Lead -> {Recon,Scanner,Enumerator,Vuln Analyst,Reporter}",
                    "Recon -> Scanner -> Enumerator -> Vuln Analyst -> Reporter",
                    "Reporter asks no one; off-chain calls default-denied",
                ],
            ),
            (
                "Nothing pentest-specific in harness/",
                [
                    "the crew is just ftes/pentest/<role>/ folders",
                    "registry discovers them at any depth; drop-in portable",
                    "e2e: Lead delegates to Recon, result flows back, audited",
                ],
            ),
        ],
        footer="Definition of Done: 104 tests pass - ruff clean - black clean - crew runs on the generic harness.",
    )


def phase10() -> Path:
    return render_infographic(
        slug="phase10_ui",
        title="Phase 10 - Enterprise UI (FastAPI + React)",
        subtitle="See and steer the fortress; the SAME guardrail engine enforces server-side.",
        sections=[
            (
                "FastAPI backend (api/main.py)",
                [
                    "read: /fortress /ftes /guardrails /matrix /audit /findings /traces",
                    "act: /scope (authorize), /ftes/validate (import preflight), /evals",
                    "/session/run (guarded run) + /session/stream (live SSE transcript)",
                    "client is never trusted - build_agent enforces guardrails server-side",
                ],
            ),
            (
                "React SPA (web/, Vite + TS + Tailwind)",
                [
                    "Dashboard (FTE cards + live run), Guardrails, Matrix",
                    "Scope Authorization, Audit ledger, Evals, Agent Import",
                    "dev proxies /api -> :8000; build -> web/dist served by FastAPI",
                ],
            ),
            (
                "Zero-build fallback",
                [
                    "api/static/index.html: a self-contained dashboard",
                    "served at / when web/dist is absent -> UI works without Node",
                ],
            ),
            (
                "docker compose up",
                [
                    "api service (uvicorn) + web service (nginx serving the SPA)",
                    "nginx proxies /api to the api service",
                    "settings/ ftes/ .harness/ mounted live",
                ],
            ),
        ],
        footer="Definition of Done: 112 tests pass - ruff clean - black clean - API tested offline via TestClient.",
    )


def phase11() -> Path:
    return render_infographic(
        slug="phase11_import_docs",
        title="Phase 11 - Import experience & docs",
        subtitle="Drop-in agents, the risk->control map, and the full authorized demo.",
        sections=[
            (
                "Agent import (portable, validated)",
                [
                    "agentfortress fte validate <folder> - schema + fortress cross-check",
                    "agentfortress fte import <folder> - refuse-then-copy into ftes/",
                    "invalid manifests are refused (ASI04 supply chain)",
                    "same validation in the UI: POST /api/ftes/validate",
                ],
            ),
            (
                "docs/SECURITY.md",
                [
                    "the full ASI01-ASI10 + LLM risk -> control mapping table",
                    "each control points at the module that enforces it",
                    "grounded in OWASP / NIST AI RMF / ISO 42001 / MITRE ATLAS",
                ],
            ),
            (
                "Final end-to-end demo (offline)",
                [
                    "agentfortress demo <domain>",
                    "human scope authorization -> Lead orchestrates the crew",
                    "recon -> scan -> enumerate -> analyze -> report",
                    "findings persisted, report written, everything audited",
                ],
            ),
            (
                "Definition of Done (global)",
                [
                    "git clone + docker compose up brings up api + web",
                    "all six components + guardrail engine, each tested",
                    "a new FTE drops in with zero changes to harness/",
                    "the matrix governs all delegation (default deny)",
                ],
            ),
        ],
        footer="Definition of Done: 116 tests pass - ruff clean - black clean - full authorized engagement, fully audited.",
    )


PHASES = {
    "phase0": phase0,
    "phase1": phase1,
    "phase2": phase2,
    "phase3": phase3,
    "phase4": phase4,
    "phase5": phase5,
    "phase6": phase6,
    "phase7": phase7,
    "phase8": phase8,
    "phase9": phase9,
    "phase10": phase10,
    "phase11": phase11,
}


def main(argv: list[str]) -> None:
    targets = argv or list(PHASES)
    for name in targets:
        if name not in PHASES:
            print(f"Unknown phase '{name}'. Known: {', '.join(PHASES)}")
            continue
        path = PHASES[name]()
        print(f"wrote {path}")


if __name__ == "__main__":
    main(sys.argv[1:])
