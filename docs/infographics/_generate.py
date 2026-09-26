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


PHASES = {"phase0": phase0}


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
