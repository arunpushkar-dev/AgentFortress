# Generates the DETAILED High-Level System Design for AgentFortress:
#   agentfortress-hld-detailed.svg  (rendered to .png by _render.py)
#
# A zoom-in on "Inside the Fortress — request flow & governance" with far more
# detail: a trust boundary, per-component capability captions, a numbered request
# lifecycle (flow perspective), an arrow-type legend (clarity), and the audit
# foundation. Reuses the shared pastel toolkit from _generate.py.
import os

from _generate import (  # shared design system + primitives
    ACCENT,
    BLUE,
    BODY,
    GREY,
    INK,
    LAV,
    MINT,
    MUTE,
    PAGE,
    PEACH,
    ROSE,
    SKY,
    SVG,
    WHITE,
    icon,
)

HERE = os.path.dirname(__file__)


# --------------------------------------------------------------------------- #
# A detailed component card: icon, single-line title, small capability captions.
# --------------------------------------------------------------------------- #
def card(s, cx, cy, w, h, title, ik, pal, details, emphasize=False):
    fill, border, badge = pal
    x, y = cx - w / 2, cy - h / 2
    sw = 2.6 if emphasize else 1.6
    s.rect(x, y, w, h, 12, fill, border, sw=sw, shadow=True)
    icon(s, ik, cx, y + 17, badge, sc=0.74 if not emphasize else 0.9)
    s.text(cx, y + 37, title, 13 if emphasize else 12, INK, 800, "middle")
    ty = y + 53
    for d in details:
        s.text(cx, ty, d, 9.3, MUTE, 500, "middle")
        ty += 11.5


def step(s, cx, cy, n, col=ACCENT):
    """A numbered flow marker."""
    s.circle(cx, cy, 10.5, col)
    s.circle(cx, cy, 10.5, "none", WHITE, sw=1.4)
    s.text(cx, cy + 3.6, str(n), 11.5, WHITE, 800, "middle")


def legend_arrow(s, x, y, col, dash, label):
    s.line(x, y, x + 34, y, col, sw=2.4, dash=dash, marker="ar")
    s.text(x + 42, y + 4, label, 11.5, BODY, 600)


def build():
    W, H = 1340, 884
    s = SVG(W, H)
    s.rect(0, 0, W, H, 0, PAGE)

    # ---------------- title + legend ---------------- #
    s.text(
        W / 2, 44, "AgentFortress — Detailed High-Level System Design", 25, ACCENT, 800, "middle"
    )
    s.text(
        W / 2,
        70,
        "How a request travels through the fortress — every input, action and output checked in code, every step recorded.",
        14,
        BODY,
        400,
        "middle",
    )
    # arrow-type legend row
    lx, ly = 150, 100
    legend_arrow(s, lx, ly, "#9AA4BD", None, "request / data flow")
    legend_arrow(s, lx + 230, ly, "#8E86D6", "5 4", "policy — Control Plane governs")
    legend_arrow(s, lx + 500, ly, "#B6A9E6", "2 5", "audit tap — recorded")
    step(s, lx + 730, ly, 1)
    s.text(lx + 748, ly + 4, "request lifecycle step", 11.5, BODY, 600)

    REQ = "#9AA4BD"  # request flow
    POL = "#8E86D6"  # policy
    AUD = "#B6A9E6"  # audit

    # ---------------- trust boundary ---------------- #
    bx, by, bw, bh = 236, 150, 846, 578
    s.rect(bx, by, bw, bh, 22, "#FCFDFF", "#C7D3EA", sw=1.8, shadow=False)
    s.add(
        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="22" fill="none" '
        f'stroke="#9FB4DA" stroke-width="1.6" stroke-dasharray="2 6"/>'
    )
    s.text(
        bx + 22,
        by + 26,
        "FORTRESS TRUST BOUNDARY · self-hosted harness",
        11.5,
        "#7C8AAE",
        800,
        spacing="0.5",
    )

    # ---------------- component coordinates ---------------- #
    clients = (120, 470)  # external (left)
    control = (659, 216)  # control plane (top, inside)
    firewall = (470, 324)  # input gate
    outguard = (848, 324)  # release gate
    gateway = (352, 462)
    engine = (568, 462)
    manager = (766, 462)
    ftes = (962, 462)
    onboard = (352, 606)
    memory = (568, 606)
    a2a = (766, 606)
    tools = (962, 606)
    llm = (1208, 664)  # external (right)

    NW, NH = 126, 84  # normal card
    TH = 98  # tall card (3 captions)

    # ---------------- arrows (drawn first, nodes on top) ---------------- #
    # 1 client -> gateway
    s.line(clients[0] + 75, clients[1], gateway[0] - NW / 2, gateway[1], REQ, sw=2.3, marker="ar")
    # 2 gateway -> prompt firewall (up)
    s.path(
        f"M {gateway[0]} {gateway[1]-NH/2} C {gateway[0]} {firewall[1]+60} {firewall[0]-70} {firewall[1]} {firewall[0]-NW/2} {firewall[1]}",
        stroke=REQ,
        sw=2.3,
        marker="ar",
    )
    # 3 prompt firewall -> engine (down-right)
    s.path(
        f"M {firewall[0]+NW/2} {firewall[1]} C {firewall[0]+80} {firewall[1]} {engine[0]} {firewall[1]+55} {engine[0]} {engine[1]-NH/2-8}",
        stroke=REQ,
        sw=2.3,
        marker="ar",
    )
    # 4 engine -> manager ; 5 manager -> ftes
    s.line(engine[0] + 78, engine[1], manager[0] - NW / 2, manager[1], REQ, sw=2.3, marker="ar")
    s.line(manager[0] + NW / 2, manager[1], ftes[0] - NW / 2, ftes[1], REQ, sw=2.3, marker="ar")
    # 6 ftes -> tools (down) ; ftes <-> memory, a2a
    s.line(ftes[0], ftes[1] + NH / 2, tools[0], tools[1] - TH / 2, REQ, sw=2.3, marker="ar")
    s.line(ftes[0] - 30, ftes[1] + NH / 2, a2a[0] + 24, a2a[1] - NH / 2, ROSE[2], sw=2, marker="ar")
    s.line(
        memory[0] + NW / 2,
        memory[1] - 6,
        engine[0] + 10,
        engine[1] + NH / 2,
        SKY[2],
        sw=2,
        dash="5 4",
        marker="arb",
    )
    # ftes <-> llm (external, dashed, crosses boundary)
    s.line(
        ftes[0] + NW / 2,
        ftes[1] + 12,
        llm[0] - 72,
        llm[1] - 12,
        GREY[2],
        sw=2,
        dash="5 4",
        marker="arb",
    )
    # 7 ftes -> output guard (up)
    s.path(
        f"M {ftes[0]} {ftes[1]-NH/2} C {ftes[0]} {outguard[1]+55} {outguard[0]+70} {outguard[1]} {outguard[0]+NW/2} {outguard[1]}",
        stroke=REQ,
        sw=2.3,
        marker="ar",
    )
    # 8 output guard -> client (governed response, long curve over the top)
    s.path(
        f"M {outguard[0]-NW/2} {outguard[1]} C {520} {210} {clients[0]} {250} {clients[0]} {clients[1]-46}",
        stroke=MINT[2],
        sw=2.3,
        marker="ar",
    )
    s.text(300, 243, "governed response", 10.5, MUTE, 600, "middle")

    # re-gate arc (over the spine): every agent action is re-checked by the engine
    s.path(
        f"M {ftes[0]} {ftes[1]-NH/2} C {ftes[0]-40} 398 {engine[0]+70} 398 {engine[0]+14} {engine[1]-NH/2-10}",
        stroke=POL,
        sw=1.8,
        dash="5 4",
        marker="arb",
    )
    s.text(
        (ftes[0] + engine[0]) / 2 + 6, 392, "every agent action re-gated", 9.8, POL, 700, "middle"
    )

    # control plane -> governance components (policy, dashed)
    s.line(
        control[0] - 120,
        control[1] + 27,
        firewall[0],
        firewall[1] - TH / 2,
        POL,
        sw=1.8,
        dash="5 4",
        marker="arb",
    )
    s.line(
        control[0],
        control[1] + 27,
        engine[0],
        engine[1] - NH / 2 - 8,
        POL,
        sw=1.8,
        dash="5 4",
        marker="arb",
    )
    s.line(
        control[0] + 120,
        control[1] + 27,
        outguard[0],
        outguard[1] - TH / 2,
        POL,
        sw=1.8,
        dash="5 4",
        marker="arb",
    )

    # audit taps (violet, dashed) from bottom-row components down to the band
    band_y = 676
    for nx in (onboard[0], memory[0], a2a[0], tools[0]):
        s.line(nx, 606 + TH / 2, nx, band_y, AUD, sw=1.6, dash="2 5", marker=None)

    # ---------------- nodes ---------------- #
    card(
        s,
        *control,
        384,
        80,
        "Control Plane · Policies",
        "policy",
        LAV,
        [
            "harness.yaml · guardrail profiles · interaction_matrix",
            "prompt-firewall & output-guard policy · operator-owned",
        ],
    )

    card(
        s,
        *firewall,
        NW,
        TH,
        "Prompt Firewall",
        "firewall",
        SKY,
        ["stops prompt injection", "& jailbreaks", "trust by source, not text"],
    )
    card(
        s,
        *outguard,
        NW,
        TH,
        "Output Guard",
        "output",
        MINT,
        ["redact secrets / PII", "schema · citations", "re-validate on release"],
    )

    card(
        s,
        *gateway,
        NW,
        NH,
        "API Gateway",
        "gateway",
        BLUE,
        ["FastAPI · SSE stream", "server-side enforced"],
    )
    card(
        s,
        *engine,
        156,
        104,
        "Guardrail Engine",
        "shield",
        BLUE,
        [
            "every Action \u2192 allow /",
            "deny / needs-approval",
            "deny-beats-allow \u00b7 fail-closed",
        ],
        emphasize=True,
    )
    card(
        s,
        *manager,
        NW,
        NH,
        "Manager",
        "manager",
        PEACH,
        ["built-in orchestrator", "live roster \u00b7 delegates"],
    )
    card(
        s,
        *ftes,
        NW,
        NH,
        "Specialist AI FTEs",
        "agents",
        MINT,
        ["portable ReAct agents", "agent.yaml + tools"],
    )

    card(
        s,
        *onboard,
        NW,
        NH,
        "Agent Onboarding",
        "onboard",
        PEACH,
        ["analyse \u2192 risk \u2192 config", "source never modified"],
    )
    card(s, *memory, NW, NH, "Memory", "audit", LAV, ["recall / remember", "per-engagement store"])
    card(
        s,
        *a2a,
        NW,
        NH,
        "A2A Broker",
        "a2a",
        ROSE,
        ["interaction matrix", "signed \u00b7 depth-capped"],
    )
    card(
        s,
        *tools,
        NW,
        TH,
        "Tools & Sandbox",
        "tools",
        SKY,
        ["tool registry", "Local / Docker sandbox", "egress proxy"],
    )

    # external nodes (outside the boundary)
    card(
        s,
        *clients,
        150,
        92,
        "Operators & Clients",
        "clients",
        BLUE,
        ["Web UI \u00b7 CLI", "REST / SSE API"],
    )
    card(
        s,
        *llm,
        150,
        NH,
        "LLM Backends",
        "llm",
        GREY,
        ["OpenAI \u00b7 Kimi \u00b7 Ollama", "pluggable \u00b7 external"],
    )

    # ---------------- audit foundation band ---------------- #
    aw = bw - 32
    s.rect(bx + 16, band_y, aw, 42, 12, "#F0EEFB", "#D2C9F1", sw=1.6, shadow=True)
    s.circle(bx + 44, band_y + 21, 14, LAV[0], LAV[1], sw=1.5)
    icon(s, "audit", bx + 44, band_y + 21, LAV[2], sc=0.62)
    s.text(bx + 68, band_y + 18, "Audit Ledger & Observability", 13, INK, 800)
    s.text(
        bx + 68,
        band_y + 34,
        "Every model call, tool call, inter-agent message & guardrail decision — hash-chained, tamper-evident, OpenTelemetry, evals.",
        10,
        BODY,
        400,
    )

    # ---------------- place the numbered step markers on the arrows ---------------- #
    step(s, (clients[0] + 75 + gateway[0] - NW / 2) / 2, clients[1] - 13, 1)
    step(s, gateway[0] - 30, (gateway[1] - NH / 2 + firewall[1]) / 2 + 6, 2)
    step(s, engine[0] - 34, (firewall[1] + engine[1] - NH / 2) / 2, 3)
    step(s, (engine[0] + 78 + manager[0] - NW / 2) / 2, engine[1] - 13, 4)
    step(s, (manager[0] + ftes[0]) / 2, manager[1] - 13, 5)
    step(s, ftes[0] + 15, (ftes[1] + NH / 2 + tools[1] - TH / 2) / 2, 6)
    step(s, ftes[0] + 34, (outguard[1] + ftes[1] - NH / 2) / 2, 7)
    step(s, 360, 255, 8)

    # ---------------- right rail: request lifecycle ---------------- #
    rx, ry, rw = 1100, 150, 214
    s.rect(rx, ry, rw, 476, 16, "#EEF4FD", "#CFE0F6", sw=1.4)
    s.text(rx + rw / 2, ry + 30, "Request Lifecycle", 15, ACCENT, 800, "middle")
    steps = [
        ("Client calls the API", "operator request in"),
        ("Input is screened", "Prompt Firewall"),
        ("The turn is gated", "Guardrail Engine"),
        ("Work is orchestrated", "Manager routes it"),
        ("Delegated to a specialist", "the AI FTE acts"),
        ("Each action re-checked", "tools run sandboxed"),
        ("Output is reviewed", "Output Guard clears it"),
        ("Governed response out", "back to the client"),
    ]
    iy = ry + 54
    for i, (t, sub) in enumerate(steps, 1):
        step(s, rx + 24, iy + 6, i)
        s.text(rx + 44, iy + 2, t, 11.5, INK, 700)
        s.text(rx + 44, iy + 17, sub, 10, MUTE, 500)
        iy += 52

    return s.render(), W, H


def main():
    svg, w, h = build()
    out = os.path.join(HERE, "agentfortress-hld-detailed.svg")
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg)
    print("wrote", out, f"{w}x{h}")


if __name__ == "__main__":
    main()
