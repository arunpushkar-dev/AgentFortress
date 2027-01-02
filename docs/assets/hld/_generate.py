# Generates the CEO-level High-Level System Design (HLD) infographic for
# AgentFortress: agentfortress-hld.svg  (rendered to .png by _render.py).
#
# Visual language mirrors the reference HLD: light pastel palette, soft rounded
# cards with line icons, a central left-to-right architecture spine with up/down
# branches, a left "focus areas" rail, a right "questions answered" rail, and a
# full-width "why it matters" footer. Executive-legible: few words, clear flow.
import os

HERE = os.path.dirname(__file__)
FONT = "system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"

# ---- pastel design system (shared with the landing graphics) --------------- #
WHITE = "#FFFFFF"
PAGE = "#FBFCFF"
INK = "#2D3350"  # headings
BODY = "#5B6379"  # body text
MUTE = "#8A93A8"  # muted captions
ACCENT = "#3D6FD6"  # heading blue (matches reference)

# card pastels: (fill, border, badge)
BLUE = ("#EAF1FE", "#C3D6F7", "#3D6FD6")
LAV = ("#EFECFB", "#D2C9F1", "#7A6BC9")
MINT = ("#E6F6EE", "#BCE4CE", "#3FA877")
PEACH = ("#FDEFE5", "#F5CFB5", "#D98A52")
ROSE = ("#FCEAF1", "#F3C5D6", "#CE6E93")
SKY = ("#E6F5FB", "#B8DEED", "#3C92B4")
GREY = ("#EEF1F6", "#D3DAE6", "#6B7490")
AMBER = ("#FFF7E9", "#F6DFAE", "#D99A2B")
HEADER = ("#EEF4FD", "#CFE0F6", "#3D6FD6")


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SVG:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.parts = []
        self.defs = []

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, rx, fill, stroke=None, sw=1.5, shadow=False, opacity=None):
        o = f' opacity="{opacity}"' if opacity is not None else ""
        st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        fil = ' filter="url(#soft)"' if shadow else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{st}{fil}{o}/>'
        )

    def circle(self, cx, cy, r, fill, stroke=None, sw=1.5, shadow=False):
        st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        fil = ' filter="url(#soft)"' if shadow else ""
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}"{st}{fil}/>')

    def line(self, x1, y1, x2, y2, stroke, sw=2, dash=None, marker="ar"):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.add(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" '
            f'stroke-width="{sw}"{d}{m} stroke-linecap="round"/>'
        )

    def path(self, d, fill="none", stroke=None, sw=2, marker=None, dash=None):
        st = (
            f' stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"'
            if stroke
            else ""
        )
        m = f' marker-end="url(#{marker})"' if marker else ""
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<path d="{d}" fill="{fill}"{st}{m}{da}/>')

    def text(self, x, y, s, size, fill, weight=400, anchor="start", spacing=None):
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.add(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}" font-family="{FONT}"{ls}>{esc(s)}</text>'
        )

    def render(self):
        defs = (
            "<defs>"
            '<filter id="soft" x="-25%" y="-25%" width="150%" height="150%">'
            '<feDropShadow dx="0" dy="3" stdDeviation="6" flood-color="#3D6FD6" flood-opacity="0.12"/>'
            "</filter>"
            '<marker id="ar" markerWidth="10" markerHeight="10" refX="6.5" refY="4" orient="auto">'
            '<path d="M0,0 L8,4 L0,8 Z" fill="#AEB6CC"/></marker>'
            '<marker id="arb" markerWidth="10" markerHeight="10" refX="6.5" refY="4" orient="auto">'
            '<path d="M0,0 L8,4 L0,8 Z" fill="#8FA0C6"/></marker>' + "".join(self.defs) + "</defs>"
        )
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" font-family="{FONT}">'
        )
        return head + defs + "".join(self.parts) + "</svg>"


# --------------------------------------------------------------------------- #
# Icons — compact line glyphs, centred at (cx, cy), drawn in colour `col`.
# --------------------------------------------------------------------------- #
def icon(s, kind, cx, cy, col, sc=1.0):
    def R(x, y, w, h, rx=2, sw=1.8):
        s.rect(cx + x * sc, cy + y * sc, w * sc, h * sc, rx, "none", col, sw=sw)

    def L(x1, y1, x2, y2, sw=1.8):
        s.line(cx + x1 * sc, cy + y1 * sc, cx + x2 * sc, cy + y2 * sc, col, sw=sw, marker=None)

    def C(x, y, r, sw=1.8, fill="none"):
        s.circle(cx + x * sc, cy + y * sc, r * sc, fill, col if fill == "none" else None, sw=sw)

    def P(d, sw=1.8):
        s.path(d, stroke=col, sw=sw)

    if kind == "clients":  # monitor + base
        R(-13, -11, 26, 17, 3)
        L(0, 6, 0, 11)
        L(-7, 11, 7, 11)
    elif kind == "gateway":  # globe
        C(0, 0, 12)
        s.add(
            f'<ellipse cx="{cx}" cy="{cy}" rx="{5*sc}" ry="{12*sc}" fill="none" '
            f'stroke="{col}" stroke-width="1.8"/>'
        )
        L(-12, 0, 12, 0)
    elif kind == "shield":  # guardrail engine
        w = 13 * sc
        top = cy - 14 * sc
        P(
            f"M {cx-w} {top+4*sc} Q {cx-w} {top} {cx-w+4*sc} {top} "
            f"L {cx+w-4*sc} {top} Q {cx+w} {top} {cx+w} {top+4*sc} "
            f"L {cx+w} {cy+2*sc} Q {cx+w} {cy+14*sc} {cx} {cy+19*sc} "
            f"Q {cx-w} {cy+14*sc} {cx-w} {cy+2*sc} Z",
            sw=2.0,
        )
        P(f"M {cx-6*sc} {cy} L {cx-1*sc} {cy+6*sc} L {cx+8*sc} {cy-6*sc}", sw=2.2)
    elif kind == "firewall":  # brick wall
        for r in range(3):
            yy = -11 + r * 8
            off = 6 if r % 2 else 0
            for c in range(-1, 2):
                R(c * 12 - 6 + off, yy, 10, 7, 1.5, sw=1.6)
    elif kind == "output":  # door/gate with check
        R(-10, -12, 20, 24, 3)
        P(f"M {cx-4*sc} {cy} L {cx-1*sc} {cy+4*sc} L {cx+6*sc} {cy-5*sc}", sw=2.0)
    elif kind == "manager":  # star in circle (orchestrator)
        C(0, 0, 12)
        P(
            f"M {cx} {cy-7*sc} L {cx+2*sc} {cy-1*sc} L {cx+8*sc} {cy-1*sc} "
            f"L {cx+3*sc} {cy+3*sc} L {cx+5*sc} {cy+9*sc} L {cx} {cy+5*sc} "
            f"L {cx-5*sc} {cy+9*sc} L {cx-3*sc} {cy+3*sc} L {cx-8*sc} {cy-1*sc} "
            f"L {cx-2*sc} {cy-1*sc} Z",
            sw=1.6,
        )
    elif kind == "agents":  # two agent heads
        for dx in (-7, 7):
            s.circle(cx + dx * sc, cy - 5 * sc, 4.2 * sc, "none", col, sw=1.7)
            P(
                f"M {cx+dx*sc-6*sc} {cy+9*sc} Q {cx+dx*sc} {cy+1*sc} {cx+dx*sc+6*sc} {cy+9*sc}",
                sw=1.7,
            )
    elif kind == "tools":  # wrench + box
        R(-12, -2, 11, 13, 2)
        P(
            f"M {cx+3*sc} {cy-9*sc} a4,4 0 1,0 5,5 L {cx+12*sc} {cy+1*sc} "
            f"L {cx+9*sc} {cy+4*sc} L {cx+3*sc} {cy-2*sc} Z",
            sw=1.7,
        )
    elif kind == "a2a":  # three linked nodes
        C(-10, 5, 4.5)
        C(10, 5, 4.5)
        C(0, -9, 4.5)
        L(-7, 1, -2, -5)
        L(7, 1, 2, -5)
        L(-6, 6, 6, 6)
    elif kind == "onboard":  # box with down-arrow into it
        R(-11, 1, 22, 12, 2)
        P(
            f"M {cx} {cy-13*sc} L {cx} {cy-1*sc} M {cx-5*sc} {cy-6*sc} L {cx} {cy-1*sc} L {cx+5*sc} {cy-6*sc}",
            sw=2.0,
        )
    elif kind == "llm":  # chip
        R(-10, -10, 20, 20, 3)
        R(-4, -4, 8, 8, 1.5)
        for d in (-6, 0, 6):
            L(d, -10, d, -14)
            L(d, 10, d, 14)
            L(-10, d, -14, d)
            L(10, d, 14, d)
    elif kind == "policy":  # sliders
        for i, yy in enumerate((-8, 0, 8)):
            L(-11, yy, 11, yy)
            s.circle(cx + (-4 + i * 5) * sc, cy + yy * sc, 3 * sc, WHITE, col, sw=1.8)
    elif kind == "audit":  # ledger lines + seal
        R(-12, -11, 24, 22, 3)
        L(-7, -4, 5, -4)
        L(-7, 1, 5, 1)
        L(-7, 6, 1, 6)
        s.circle(cx + 8 * sc, cy + 7 * sc, 4 * sc, WHITE, col, sw=1.8)
    elif kind == "scale":  # bars
        for i, hh in enumerate((6, 11, 16)):
            s.rect(
                cx + (-10 + i * 8) * sc, cy + (8 - hh) * sc, 5 * sc, hh * sc, 1, "none", col, sw=1.7
            )
    elif kind == "lock":  # padlock
        R(-9, 0, 18, 13, 3)
        P(
            f"M {cx-6*sc} {cy} L {cx-6*sc} {cy-6*sc} A 6 6 0 0 1 {cx+6*sc} {cy-6*sc} L {cx+6*sc} {cy}",
            sw=1.8,
        )
    elif kind == "target":  # focus areas / HLD emblem
        C(0, 0, 13, sw=2.0)
        C(0, 0, 6, sw=2.0)
        s.circle(cx, cy, 2 * sc, col)
    elif kind == "bulb":
        C(0, -3, 9)
        L(-4, 9, 4, 9)
        L(-3, 12, 3, 12)
    elif kind == "handshake":
        L(-11, 0, -3, -5)
        L(11, 0, 3, -5)
        P(f"M {cx-3*sc} {cy-5*sc} L {cx} {cy+4*sc} L {cx+3*sc} {cy-5*sc}", sw=1.8)


# --------------------------------------------------------------------------- #
# A component card: soft pastel rounded box with icon above a centred label.
# --------------------------------------------------------------------------- #
def node(s, cx, cy, w, h, title_lines, ik, pal, sub=None, emphasize=False):
    fill, border, badge = pal
    x, y = cx - w / 2, cy - h / 2
    sw = 2.4 if emphasize else 1.6
    s.rect(x, y, w, h, 13, fill, border, sw=sw, shadow=True)
    icon(s, ik, cx, y + 22, badge, sc=0.92 if not emphasize else 1.05)
    ty = y + 44 + (2 if emphasize else 0)
    tw = 13 if emphasize else 11.5
    for i, ln in enumerate(title_lines):
        s.text(cx, ty + i * 13, ln, tw, INK, 800 if emphasize else 700, "middle")
    if sub:
        s.text(cx, y + h - 7, sub, 9.3, MUTE, 600, "middle")


def build():
    W, H = 1160, 690
    s = SVG(W, H)
    s.rect(0, 0, W, H, 0, PAGE)

    # ---------------- header ---------------- #
    hf, hb, hbad = HEADER
    s.rect(24, 16, W - 48, 80, 16, hf, hb, sw=1.6, shadow=True)
    s.circle(74, 56, 26, WHITE, hbad, sw=2)
    icon(s, "target", 74, 56, hbad, sc=1.15)
    s.text(118, 48, "AgentFortress — High-Level System Design", 25, INK, 800)
    s.text(
        118,
        74,
        "A self-hosted control plane where any AI agent runs inside a hardened harness. Every action an agent "
        "attempts is governed by code — not trust — and recorded.",
        14.5,
        BODY,
        400,
    )

    # ---------------- left rail: Architectural Pillars ---------------- #
    lx, ly, lw, lh = 24, 112, 214, 398
    s.rect(lx, ly, lw, lh, 16, "#F4F7FC", "#DDE6F3", sw=1.4)
    s.text(lx + lw / 2, ly + 34, "Architectural Pillars", 16, ACCENT, 800, "middle")
    pillars = [
        ("shield", ["Govern every action", "in code, fail-closed"], BLUE),
        ("onboard", ["Import any agent,", "any framework"], PEACH),
        ("firewall", ["Check what goes in", "and what comes out"], SKY),
        ("audit", ["Record everything,", "verifiably"], LAV),
        ("policy", ["Operator-owned", "policy & scope"], MINT),
    ]
    iy = ly + 64
    for ik, lines, (f, b, bad) in pillars:
        s.circle(lx + 34, iy + 18, 19, f, b, sw=1.5)
        icon(s, ik, lx + 34, iy + 18, bad, sc=0.72)
        for i, ln in enumerate(lines):
            s.text(lx + 62, iy + 13 + i * 16, ln, 12.5, INK, 600 if i else 700)
        iy += 66

    # ---------------- right rail: What This HLD Answers ---------------- #
    rx, ry, rw, rh = W - 238, 112, 214, 398
    s.rect(rx, ry, rw, rh, 16, "#EEFaf3", "#CCEAD9", sw=1.4)
    s.text(rx + rw / 2, ry + 34, "What This HLD Answers", 16, "#2E9466", 800, "middle")
    qs = [
        ("shield", ["How do we keep AI", "agents under control?"], MINT),
        ("onboard", ["Can we use agents from", "any vendor or framework?"], PEACH),
        ("output", ["How is sensitive data", "kept from leaking?"], SKY),
        ("audit", ["Can we prove exactly", "what an agent did?"], LAV),
        ("scale", ["How does it scale and", "stay reliable?"], BLUE),
    ]
    iy = ry + 64
    for ik, lines, (f, b, bad) in qs:
        s.circle(rx + 34, iy + 18, 19, f, b, sw=1.5)
        icon(s, ik, rx + 34, iy + 18, bad, sc=0.72)
        for i, ln in enumerate(lines):
            s.text(rx + 62, iy + 13 + i * 16, ln, 12, INK, 600 if i else 700)
        iy += 66

    # ---------------- centre: architecture ---------------- #
    cxm = (lx + lw + rx) / 2  # centre-of-diagram x
    s.text(cxm, 120, "Inside the Fortress — request flow & governance", 17, ACCENT, 800, "middle")

    NW, NH = 96, 74  # standard node
    GH = 72  # governance gate node height
    spineY = 322
    # spine nodes
    clients = (300, spineY)
    gateway = (408, spineY)
    engine = (548, spineY)
    manager = (676, spineY)
    ftes = (792, spineY)

    # top governance row
    prompt = (468, 234)
    outg = (628, 234)
    policy = (548, 162)  # control plane feeds the engine

    # bottom row
    onboard = (372, 452)
    a2a = (600, 452)
    tools = (720, 452)
    llm = (840, 452)

    GOV = "#B9C4DB"  # governance / audit connector colour

    # --- main spine arrows (solid) --- #
    def edge(a, b, wa=NW, wb=NW, sw=2.2, col="#AEB6CC", dash=None, marker="ar"):
        s.line(a[0] + wa / 2, a[1], b[0] - wb / 2, b[1], col, sw=sw, dash=dash, marker=marker)

    edge(clients, gateway)
    # gateway -> engine (passes through prompt firewall, shown above)
    s.line(gateway[0] + NW / 2, spineY, engine[0] - 62, spineY, "#AEB6CC", sw=2.2, marker="ar")
    edge(engine, manager, wa=120)
    edge(manager, ftes)

    # --- prompt firewall (input gate): gateway up to firewall, down to engine --- #
    s.path(
        f"M {gateway[0]} {gateway[1]-NH/2} C {gateway[0]} {prompt[1]+40} {prompt[0]-60} {prompt[1]} {prompt[0]-NW/2} {prompt[1]}",
        stroke=SKY[1],
        sw=2,
        marker="arb",
        dash="5 4",
    )
    s.path(
        f"M {prompt[0]+NW/2} {prompt[1]} C {prompt[0]+70} {prompt[1]} {engine[0]} {prompt[1]+40} {engine[0]} {engine[1]-NH/2-6}",
        stroke=SKY[1],
        sw=2,
        marker="arb",
        dash="5 4",
    )

    # --- control plane -> engine (dashed, governs) --- #
    s.line(
        policy[0], policy[1] + 30, engine[0], engine[1] - 48, LAV[1], sw=2, dash="5 4", marker="arb"
    )

    # --- output guard: manager/engine up to output guard, then back to clients --- #
    s.path(
        f"M {manager[0]} {manager[1]-NH/2} C {manager[0]} {outg[1]+40} {outg[0]+50} {outg[1]} {outg[0]+NW/2} {outg[1]}",
        stroke=MINT[1],
        sw=2,
        marker="arb",
    )
    s.path(
        f"M {outg[0]-NW/2} {outg[1]} C {clients[0]+60} {outg[1]-34} {clients[0]} {clients[1]-NH/2-60} {clients[0]} {clients[1]-NH/2-4}",
        stroke=MINT[1],
        sw=2,
        marker="arb",
    )
    s.text(clients[0] - 2, clients[1] - NH / 2 - 16, "governed response", 9.5, MUTE, 600, "middle")

    # --- bottom branches --- #
    # onboarding -> manager (adds agents to the roster)
    s.path(
        f"M {onboard[0]} {onboard[1]-NH/2} C {onboard[0]} {onboard[1]-50} {manager[0]-40} {manager[1]+44} {manager[0]-10} {manager[1]+NH/2}",
        stroke=PEACH[1],
        sw=2,
        marker="arb",
        dash="5 4",
    )
    # a2a <-> ftes (delegation)
    s.line(
        a2a[0] + 10, a2a[1] - NH / 2, ftes[0] - 20, ftes[1] + NH / 2, ROSE[1], sw=2, marker="arb"
    )
    # tools <- ftes
    s.line(ftes[0], ftes[1] + NH / 2, tools[0], tools[1] - NH / 2, "#AEB6CC", sw=2, marker="ar")
    # llm <-> ftes
    s.line(
        ftes[0] + 20,
        ftes[1] + NH / 2,
        llm[0] - 6,
        llm[1] - NH / 2,
        GREY[1],
        sw=2,
        dash="5 4",
        marker="arb",
    )

    # --- nodes (draw after edges so they sit on top) --- #
    node(s, *policy, 134, 50, ["Control Plane · Policies"], "policy", LAV)
    node(s, *prompt, NW, GH, ["Prompt", "Firewall"], "firewall", SKY, sub="input gate")
    node(s, *outg, NW, GH, ["Output", "Guard"], "output", MINT, sub="release gate")

    node(s, *clients, NW, NH, ["Operators", "& Clients"], "clients", BLUE, sub="Web · CLI · API")
    node(s, *gateway, NW, NH, ["API", "Gateway"], "gateway", LAV, sub="FastAPI")
    node(
        s,
        *engine,
        120,
        88,
        ["Guardrail", "Engine"],
        "shield",
        BLUE,
        sub="allow · deny · approve",
        emphasize=True,
    )
    node(s, *manager, NW, NH, ["Manager", "(orchestrator)"], "manager", PEACH)
    node(s, *ftes, NW, NH, ["Specialist", "AI FTEs"], "agents", MINT, sub="the agents")

    node(s, *onboard, NW, NH, ["Agent", "Onboarding"], "onboard", PEACH, sub="import any agent")
    node(s, *a2a, NW, NH, ["A2A", "Broker"], "a2a", ROSE, sub="agent-to-agent")
    node(s, *tools, NW, NH, ["Tools &", "Sandbox"], "tools", SKY, sub="isolated")
    node(s, *llm, NW, NH, ["LLM", "Backends"], "llm", GREY, sub="pluggable")

    # --- audit band under the diagram --- #
    by = 522
    bx, bw = 264, rx - 264 - 12
    s.rect(bx, by, bw, 50, 13, "#F0EEFB", "#D2C9F1", sw=1.5, shadow=True)
    s.circle(bx + 30, by + 25, 16, LAV[0], LAV[1], sw=1.5)
    icon(s, "audit", bx + 30, by + 25, LAV[2], sc=0.7)
    s.text(bx + 56, by + 21, "Audit Ledger & Observability", 14, INK, 800)
    s.text(
        bx + 56,
        by + 39,
        "Every model call, tool call, inter-agent message and guardrail decision — hash-chained, tamper-evident, verifiable.",
        11,
        BODY,
        400,
    )
    # dashed taps from engine & ftes down into the band
    for nx in (engine[0], ftes[0]):
        s.line(nx, spineY + 44, nx, by, GOV, sw=1.6, dash="3 4", marker=None)

    # ---------------- footer: Why It Matters ---------------- #
    fy = 600
    af, ab, abad = AMBER
    s.rect(24, fy, W - 48, 74, 16, af, ab, sw=1.5, shadow=True)
    s.circle(70, fy + 37, 22, WHITE, abad, sw=2)
    icon(s, "bulb", 70, fy + 37, abad, sc=1.0)
    s.text(106, fy + 30, "Why It Matters", 16, "#B7781F", 800)
    s.text(
        106,
        fy + 52,
        "Productivity from the agents, control from the platform —",
        12.5,
        BODY,
        400,
    )
    s.text(
        106,
        fy + 68,
        "governance enforced by code, proven by an audit trail.",
        12.5,
        BODY,
        400,
    )
    chips = [
        ("lock", "Secure", "by design", BLUE),
        ("handshake", "Vendor", "neutral", PEACH),
        ("audit", "Audit", "ready", LAV),
        ("scale", "Enterprise", "ready", MINT),
    ]
    cx0 = 690
    for ik, l1, l2, (f, b, bad) in chips:
        s.circle(cx0, fy + 37, 15, f, b, sw=1.4)
        icon(s, ik, cx0, fy + 37, bad, sc=0.6)
        s.text(cx0 + 21, fy + 33, l1, 11, INK, 700)
        s.text(cx0 + 21, fy + 47, l2, 11, INK, 700)
        cx0 += 112

    return s.render(), W, H


def main():
    svg, w, h = build()
    out = os.path.join(HERE, "agentfortress-hld.svg")
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg)
    print("wrote", out, f"{w}x{h}")


if __name__ == "__main__":
    main()
